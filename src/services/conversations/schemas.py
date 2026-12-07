from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AliasPath, BaseModel, ConfigDict, Field, computed_field

from src.core.enums import ConversationState, SearchRefKind
from src.core.search import SearchRefMixin
from src.core.timezones import LocalDatetime
from src.models import SERVICE_WINDOW


class MessagePreview(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    content: str | None
    direction: str
    content_type: str | None
    external_error: str | None = Field(default=None, validation_alias=AliasPath("content_attributes", "external_error"))
    created_at: LocalDatetime = Field(validation_alias="chatwoot_created_at")


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    chatwoot_id: int
    chatwoot_inbox_id: int | None
    customer_id: UUID = Field(validation_alias=AliasPath("viewer", "id"))
    customer_name: str = Field(validation_alias=AliasPath("viewer", "name"))
    phone: str = Field(validation_alias=AliasPath("viewer", "phone"))
    whatsapp_phone: str | None = Field(validation_alias=AliasPath("viewer", "whatsapp_phone"))
    order_external_id: str | None
    shared_with: list[str]
    status: ConversationState
    last_inbound_at: LocalDatetime | None
    last_message_at: LocalDatetime | None
    unanswered_count: int
    last_message: MessagePreview
    created_at: LocalDatetime

    @computed_field
    @property
    def is_open(self) -> bool:
        """Whether the WhatsApp 24h window is open — i.e. free-form replies are allowed."""
        return self.last_inbound_at is not None and self.last_inbound_at >= datetime.now(UTC) - SERVICE_WINDOW

    @computed_field
    @property
    def window_expires_at(self) -> LocalDatetime | None:
        return None if self.last_inbound_at is None else self.last_inbound_at + SERVICE_WINDOW


class ConversationCountsOut(BaseModel):
    needs_response: int
    awaiting_customer: int
    snoozed: int
    undelivered: int


class ConversationSearchOut(SearchRefMixin[int]):
    REF_KIND = SearchRefKind.CONVERSATION
    kind: Literal[SearchRefKind.CONVERSATION] = SearchRefKind.CONVERSATION
    customer_name: str
    order_external_id: str | None
    status: ConversationState
    last_message_at: LocalDatetime | None


class ProductSearchOut(SearchRefMixin[UUID]):
    REF_KIND = SearchRefKind.PRODUCT
    kind: Literal[SearchRefKind.PRODUCT] = SearchRefKind.PRODUCT
    name: str
    sku: str | None
    pnk: str | None
    external_id: str
    image_url: str | None


ConversationSearchItem = Annotated[ConversationSearchOut | ProductSearchOut, Field(discriminator="kind")]


class ConversationStatusOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: ConversationState
    updated_at: LocalDatetime


class AttachmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    file_type: str
    content_type: str
    extension: str | None
    file_size: int
    data_url: str = Field(validation_alias="chatwoot_data_url")
    thumb_url: str | None = Field(validation_alias="chatwoot_thumb_url")


class TemplateButtonOut(BaseModel):
    text: str
    url: str


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    direction: str
    content: str | None
    content_type: str | None
    status: str | None
    external_error: str | None = Field(default=None, validation_alias=AliasPath("content_attributes", "external_error"))
    resendable_dispatch_id: int | None = None
    header_url: str | None = None
    button: TemplateButtonOut | None = None
    is_private: bool
    sent_by_user_id: UUID | None
    chatwoot_created_at: LocalDatetime
    created_at: LocalDatetime
    attachments: list[AttachmentOut]
