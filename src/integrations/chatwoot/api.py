from typing import Any, Protocol

from src.core.enums import MessageDirection
from src.integrations.chatwoot.schemas import ChatwootConversation, OutboundAttachment, TemplateParams


class ChatwootApi(Protocol):
    """Services and webhook checks depend on this, so a stand-in can replace Chatwoot without them knowing."""

    webhook_secret: str

    async def find_or_create_contact(self, *, phone: str, name: str, inbox_id: int) -> int: ...

    async def create_conversation(
        self,
        *,
        source_id: str,
        contact_id: int,
        inbox_id: int,
    ) -> ChatwootConversation: ...

    async def list_messages(self, conversation_id: int) -> list[dict[str, Any]]: ...

    async def create_message(
        self,
        *,
        conversation_id: int,
        content: str,
        message_type: MessageDirection = MessageDirection.OUTGOING,
        private: bool = False,
        template_params: TemplateParams | None = None,
        attachments: list[OutboundAttachment] | None = None,
    ) -> dict[str, Any]: ...
