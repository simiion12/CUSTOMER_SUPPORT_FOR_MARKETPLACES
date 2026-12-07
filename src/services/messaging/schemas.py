from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

from src.core.enums import CallOutcome, MessageDirection, OrderStatus, TemplateStage
from src.core.timezones import LocalDatetime
from src.integrations.chatwoot.schemas import TemplateParams


@dataclass(frozen=True)
class DueItem:
    credential_id: UUID
    credential_name: str
    order_id: UUID
    order_external_id: str
    order_display_name: str
    product_id: UUID
    customer_id: UUID
    customer_name: str
    phone: str
    product_name: str
    product_display_name: str
    order_summary: str
    pnk: str | None
    review_url: str | None
    storefront_url: str | None
    order_status: OrderStatus
    message_rule_id: UUID
    template_name: str
    stage: str
    chatwoot_inbox_id: int
    chatwoot_account_id: int
    click_token: str | None = None
    order_token: str | None = None
    triggered_by_user_id: UUID | None = None

    @property
    def wa_id(self) -> str:
        return self.phone.lstrip("+")


@dataclass(frozen=True)
class TemplateMessage:
    content: str
    params: TemplateParams


class ChatwootAttachmentIn(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    chatwoot_attachment_id: int = Field(validation_alias="id")
    file_type: str
    content_type: str
    extension: str | None = None
    file_size: int
    chatwoot_data_url: str = Field(validation_alias="data_url")
    chatwoot_thumb_url: str | None = Field(default=None, validation_alias="thumb_url")


class ChatwootMessageIn(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    chatwoot_id: int = Field(validation_alias="id")
    external_id: str | None = Field(default=None, validation_alias="source_id")
    direction: MessageDirection = Field(validation_alias="message_type")
    content: str | None = None
    content_type: str | None = None
    content_attributes: dict[str, Any] = Field(default_factory=dict)
    is_private: bool = Field(default=False, validation_alias=AliasChoices("private", "is_private"))
    status: str | None = None
    chatwoot_created_at: datetime = Field(validation_alias="created_at")
    attachments: list[ChatwootAttachmentIn] = Field(default_factory=list)

    @field_validator("direction", mode="before")
    @classmethod
    def _normalize_direction(cls, value: int | str) -> str:
        return MessageDirection.from_chatwoot(value) if isinstance(value, int) else value

    @field_validator("chatwoot_created_at", mode="before")
    @classmethod
    def _normalize_created_at(cls, value: int | str | datetime) -> datetime:
        if isinstance(value, datetime):
            return value
        if isinstance(value, int):
            return datetime.fromtimestamp(value, tz=UTC)
        return datetime.fromisoformat(value)

    def row(self, *, conversation_id: int) -> dict[str, Any]:
        return self.model_dump(exclude={"attachments"}) | {"conversation_id": conversation_id}


class OrderMessageIn(BaseModel):
    stage: TemplateStage
    product_id: UUID


class MessageOptionQuery(BaseModel):
    product_id: UUID


class MessageOptionOut(BaseModel):
    stage: TemplateStage
    name: str | None
    preview: str
    header_url: str | None
    outcomes: list[CallOutcome]
    sent_at: LocalDatetime | None
