import time
from collections import defaultdict
from itertools import count
from typing import Any
from uuid import UUID

from redis.asyncio import Redis

from src.core.config import settings
from src.core.enums import MessageDirection
from src.core.storage import FileStorage
from src.core.timezones import DEFAULT_TIMEZONE
from src.integrations.chatwoot.api import ChatwootApi
from src.integrations.chatwoot.schemas import ChatwootConversation, OutboundAttachment, TemplateParams
from src.integrations.sellup.api import MainApi
from src.integrations.sellup.schemas import ExpenseCreateRequest, MainCredentials, OrderConfirmationRequest


class FakeChatwootClient(ChatwootApi):
    """Answers from memory in Chatwoot's own shapes, so every consumer of a real reply runs unchanged."""

    ID_KEY = "fake:chatwoot:ids"

    def __init__(self, *, account_id: int, agent_id: int, webhook_secret: str, ids: Redis) -> None:
        self._account_id = account_id
        self._agent_id = agent_id
        self.webhook_secret = webhook_secret
        self._ids = ids
        self._contacts: dict[str, int] = {}
        self._conversations: dict[tuple[int, str], int] = {}
        self._messages: defaultdict[int, list[dict[str, Any]]] = defaultdict(list)

    async def find_or_create_contact(self, *, phone: str, name: str, inbox_id: int) -> int:
        if phone not in self._contacts:
            self._contacts[phone] = await self._next_id()
        return self._contacts[phone]

    async def create_conversation(
        self,
        *,
        source_id: str,
        contact_id: int,
        inbox_id: int,
    ) -> ChatwootConversation:
        if (inbox_id, source_id) not in self._conversations:
            self._conversations[inbox_id, source_id] = await self._next_id()
        return ChatwootConversation(id=self._conversations[inbox_id, source_id])

    async def list_messages(self, conversation_id: int) -> list[dict[str, Any]]:
        return self._messages[conversation_id]

    async def create_message(
        self,
        *,
        conversation_id: int,
        content: str,
        message_type: MessageDirection = MessageDirection.OUTGOING,
        private: bool = False,
        template_params: TemplateParams | None = None,
        attachments: list[OutboundAttachment] | None = None,
    ) -> dict[str, Any]:
        """No webhook ever follows a fake send, so the payload already carries the wamid a delivery would add."""
        message_id = await self._next_id()
        message = {
            "id": message_id,
            "content": content,
            "account_id": self._account_id,
            "conversation_id": conversation_id,
            "message_type": {
                MessageDirection.INCOMING: 0,
                MessageDirection.OUTGOING: 1,
                MessageDirection.TEMPLATE: 3,
            }[message_type],
            "content_type": "text",
            "status": "sent",
            "content_attributes": {},
            "additional_attributes": (
                {"template_params": template_params.model_dump(exclude_none=True)}
                if template_params is not None
                else {}
            ),
            "created_at": int(time.time()),
            "private": private,
            "source_id": None if private else f"wamid.fake{message_id}",
            "sender": {"id": self._agent_id, "type": "user"},
            **({"attachments": [await self._attachment(message_id, a) for a in attachments]} if attachments else {}),
        }
        self._messages[conversation_id].append(message)
        return message

    async def _attachment(self, message_id: int, attachment: OutboundAttachment) -> dict[str, Any]:
        attachment_id = await self._next_id()
        kind = attachment.content_type.partition("/")[0]
        return {
            "id": attachment_id,
            "message_id": message_id,
            "file_type": kind if kind in ("image", "audio", "video") else "file",
            "account_id": self._account_id,
            "extension": None,
            "data_url": f"{settings.chatwoot.base_url}/rails/active_storage/blobs/{attachment_id}/{attachment.filename}",
            "thumb_url": None,
            "file_size": len(attachment.content),
            "content_type": attachment.content_type,
        }

    async def _next_id(self) -> int:
        return int(await self._ids.zincrby(self.ID_KEY, 1, "next"))


class FakeMainApi(MainApi):
    """Grants no credentials, so a demo run can never open SellUp data to anyone."""

    def __init__(self) -> None:
        self._expense_ids = count(1)

    async def fetch_credentials(
        self, *, token: str, organization_id: UUID | None, group_id: UUID | None
    ) -> MainCredentials:
        return MainCredentials(credentials=[], timezone=DEFAULT_TIMEZONE)

    async def create_expense(self, *, token: str, request: ExpenseCreateRequest) -> int:
        return next(self._expense_ids)

    async def delete_expense_by_source(self, *, token: str, source_key: str) -> None:
        pass

    async def send_order_answer(self, request: OrderConfirmationRequest) -> None:
        pass


class FakeFileStorage(FileStorage):
    """Keeps published files in memory, so manuals upload with no bucket behind them."""

    def __init__(self, *, base_url: str) -> None:
        self._base_url = base_url
        self._files: dict[str, bytes] = {}

    async def put(self, key: str, data: bytes, *, content_type: str, cache_control: str) -> str:
        self._files[key] = data
        return f"{self._base_url}/{key}"

    async def delete(self, key: str) -> None:
        self._files.pop(key, None)

    async def invalidate(self, *keys: str) -> None:
        pass
