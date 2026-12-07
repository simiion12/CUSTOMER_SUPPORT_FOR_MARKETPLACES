from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from pydantic import Field, TypeAdapter, field_validator

from src.core.enums import MessageDirection, MessageStatus
from src.events.base import Event


class ChatwootSender(Event):
    id: int | None = None
    name: str | None = None
    email: str | None = None
    phone_number: str | None = None


class ChatwootContactInbox(Event):
    id: int | None = None
    contact_id: int | None = None


class ChatwootConversation(Event):
    id: int | None = None
    display_id: int | None = None
    status: str | None = None
    contact_inbox: ChatwootContactInbox | None = None
    additional_attributes: dict[str, Any] = Field(default_factory=dict)


class ChatwootAccount(Event):
    id: int | None = None
    name: str | None = None


class ChatwootInbox(Event):
    id: int | None = None
    name: str | None = None


class ChatwootAttachment(Event):
    id: int
    file_type: str
    extension: str | None = None
    content_type: str
    file_size: int
    data_url: str
    thumb_url: str | None = None


class _ChatwootMessageEvent(Event):
    id: int
    account_id: int
    content: str | None = None
    created_at: int | str | None = None

    @field_validator("created_at", mode="before")
    @classmethod
    def _coerce_created_at(cls, v: Any) -> int | None:
        if v is None:
            return None
        if isinstance(v, int):
            return v
        try:
            return int(datetime.fromisoformat(str(v)).timestamp())
        except ValueError, TypeError:
            return None

    message_type: MessageDirection
    content_type: str = "text"
    content_attributes: dict[str, Any] = Field(default_factory=dict)
    additional_attributes: dict[str, Any] = Field(default_factory=dict)
    source_id: str | None = None
    is_private: bool = False
    status: str | None = None
    delivery_id: str | None = None
    sender: ChatwootSender = Field(default_factory=ChatwootSender)
    conversation: ChatwootConversation = Field(default_factory=ChatwootConversation)
    account: ChatwootAccount = Field(default_factory=ChatwootAccount)
    inbox: ChatwootInbox | None = None
    attachments: list[ChatwootAttachment] = Field(default_factory=list)

    @property
    def is_outbound(self) -> bool:
        return self.message_type in {MessageDirection.OUTGOING, MessageDirection.TEMPLATE}

    @property
    def is_human_reply(self) -> bool:
        """A WhatsApp template arrives as outgoing with template_params; only a typed reply answers the customer."""
        return self.message_type == MessageDirection.OUTGOING and "template_params" not in self.additional_attributes

    @property
    def external_error(self) -> str | None:
        error = self.content_attributes.get("external_error")
        return str(error) if error else None

    @property
    def is_media_error(self) -> bool:
        """Meta code 131053 means its fetch of the header image failed, which a later send can pass."""
        return self.external_error is not None and "131053" in self.external_error

    @property
    def delivery_status(self) -> MessageStatus | None:
        """Meta's verdict on a send: an external_error fails it, a wamid confirms it, anything else says nothing."""
        if self.external_error:
            return MessageStatus.FAILED
        return MessageStatus.SENT if self.source_id else None

    @property
    def dedupe_key(self) -> str | None:
        """Chatwoot never redelivers, so without its delivery id there is nothing to dedupe on."""
        return f"cw:{self.event}:{self.delivery_id}" if self.delivery_id else None

    @property
    def created_at_dt(self) -> datetime | None:
        return None if self.created_at is None else datetime.fromtimestamp(self.created_at, tz=UTC)


class MessageCreatedEvent(_ChatwootMessageEvent):
    event: Literal["message_created"]


class MessageUpdatedEvent(_ChatwootMessageEvent):
    event: Literal["message_updated"]


ChatwootWebhookEvent = Annotated[
    MessageCreatedEvent | MessageUpdatedEvent,
    Field(discriminator="event"),
]
cw_event_adapter: TypeAdapter[ChatwootWebhookEvent] = TypeAdapter(ChatwootWebhookEvent)
