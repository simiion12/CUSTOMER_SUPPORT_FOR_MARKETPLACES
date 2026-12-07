from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.enums import ConversationOrder, ConversationState, MessageStatus
from src.core.exceptions import (
    DuplicateSendError,
    NotFoundError,
    ServiceWindowClosedError,
)
from src.core.redis import RedisManager
from src.core.search import Search, SearchPage
from src.integrations.chatwoot.client import ChatwootClients
from src.integrations.chatwoot.schemas import OutboundAttachment
from src.models import SERVICE_WINDOW, Conversation, Message
from src.services.conversations.repository import ConversationRepository
from src.services.conversations.schemas import (
    ConversationCountsOut,
    ConversationSearchItem,
    MessageOut,
    TemplateButtonOut,
)
from src.services.messaging.repository import MessageRepository
from src.services.messaging.schemas import ChatwootMessageIn


class ConversationService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        clients: ChatwootClients,
        redis: RedisManager,
    ) -> None:
        self._session = session
        self._repo = ConversationRepository(session)
        self._messages = MessageRepository(session)
        self._clients = clients
        self._redis = redis

    async def list_conversations(
        self,
        *,
        credential_ids: list[UUID],
        status: ConversationState | None,
        open: bool | None,
        failed: bool | None,
        conversation_ids: list[int] | None,
        order_ids: list[UUID],
        product_ids: list[UUID] | None,
        limit: int,
        offset: int,
        order_by: ConversationOrder | None = None,
    ) -> list[Conversation]:
        return await self._repo.list_for_credential(
            order_by=order_by,
            credential_ids=credential_ids,
            status=status,
            open=open,
            failed=failed,
            conversation_ids=conversation_ids,
            order_ids=order_ids,
            product_ids=product_ids,
            limit=limit,
            offset=offset,
        )

    async def count_conversations(self, *, credential_ids: list[UUID]) -> ConversationCountsOut:
        return ConversationCountsOut(**await self._repo.counts_for_credential(credential_ids=credential_ids))

    async def search_conversations(
        self, *, credential_ids: list[UUID], search: Search
    ) -> SearchPage[ConversationSearchItem]:
        return await self._repo.search_for_credential(credential_ids=credential_ids, search=search)

    async def get_conversation(self, *, credential_ids: list[UUID], conversation_id: int) -> Conversation:
        conv = await self._repo.find_for_credential(credential_ids=credential_ids, conversation_id=conversation_id)
        if conv is None:
            raise NotFoundError("conversation not found")
        return conv

    async def list_messages(
        self, *, credential_ids: list[UUID], conversation_id: int, limit: int, before_id: int | None
    ) -> list[MessageOut]:
        await self.get_conversation(credential_ids=credential_ids, conversation_id=conversation_id)
        rows = await self._repo.list_messages(conversation_id=conversation_id, limit=limit, before_id=before_id)
        return [
            MessageOut.model_validate(row["Message"]).model_copy(
                update={
                    "resendable_dispatch_id": row["dispatch_id"]
                    if row["dispatch_status"] == MessageStatus.FAILED
                    else None,
                    "header_url": row["header_url"],
                    "button": (
                        TemplateButtonOut(text=row["button_text"], url=row["button_url"])
                        if row["button_text"] is not None and row["button_url"] is not None
                        else None
                    ),
                }
            )
            for row in rows
        ]

    async def send_reply(
        self,
        *,
        credential_ids: list[UUID],
        conversation_id: int,
        content: str,
        attachments: list[OutboundAttachment],
        idempotency_key: str,
        caller_id: UUID,
    ) -> Message:
        """Send an agent reply and persist the canonical response (read-your-writes).

        The conversation already exists and is linked to a customer (the read API
        wouldn't have surfaced it otherwise), so only the message row is written;
        the webhook echo and status updates reconcile onto the same ``chatwoot_id``.
        """
        conv = await self.get_conversation(credential_ids=credential_ids, conversation_id=conversation_id)

        if conv.last_inbound_at is None or conv.last_inbound_at < datetime.now(UTC) - SERVICE_WINDOW:
            raise ServiceWindowClosedError()

        api = self._clients[conv.chatwoot_account_id]
        if not await self._redis.claim_outbound_send(idempotency_key):
            raise DuplicateSendError()

        try:
            payload = await api.create_message(
                conversation_id=conv.chatwoot_id,
                content=content,
                attachments=attachments or None,
            )
        except Exception:
            # The send didn't land — free the key so a genuine retry can proceed.
            await self._redis.release_outbound_send(idempotency_key)
            raise

        msg = ChatwootMessageIn.model_validate(payload)
        message_id = await self._messages.insert_owning_sender(msg, conversation_id=conv.id, sent_by_user_id=caller_id)
        await self._repo.mark_awaiting_customer(conv.id)
        await self._session.commit()
        return await self._repo.get_message_with_attachments(message_id)

    async def resolve(self, *, credential_ids: list[UUID], conversation_id: int) -> Conversation:
        return await self._set_status(
            credential_ids=credential_ids, conversation_id=conversation_id, status=ConversationState.RESOLVED
        )

    async def snooze(self, *, credential_ids: list[UUID], conversation_id: int) -> Conversation:
        return await self._set_status(
            credential_ids=credential_ids, conversation_id=conversation_id, status=ConversationState.SNOOZED
        )

    async def _set_status(
        self, *, credential_ids: list[UUID], conversation_id: int, status: ConversationState
    ) -> Conversation:
        conv = await self.get_conversation(credential_ids=credential_ids, conversation_id=conversation_id)
        await self._repo.set_status(conv.id, status)
        await self._session.commit()
        await self._session.refresh(conv)
        return conv
