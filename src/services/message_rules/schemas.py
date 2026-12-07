from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.core.enums import Delivery, TemplateStage
from src.core.timezones import LocalDatetime
from src.services.messaging.params import TemplateParam


class MessageRuleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    stage: TemplateStage
    template_id: UUID
    media_url: str | None = Field(default=None, max_length=1000)
    body_params: list[TemplateParam]
    delivery: Delivery
    day_offset: int = Field(ge=0)
    allowed_weekdays: list[int]
    enforce_send_window: bool
    enabled: bool
    all_products: bool
    product_ids: list[UUID]

    @field_validator("allowed_weekdays")
    @classmethod
    def _weekday_range(cls, days: list[int]) -> list[int]:
        if not days or any(d not in range(7) for d in days):
            raise ValueError("allowed_weekdays must be a non-empty subset of 0..6")
        return sorted(set(days))

    @field_validator("product_ids")
    @classmethod
    def _distinct(cls, product_ids: list[UUID]) -> list[UUID]:
        return sorted(set(product_ids))


class MessageRuleIn(MessageRuleUpdate):
    credential_id: UUID


class MessageRuleOut(MessageRuleIn):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: LocalDatetime
    updated_at: LocalDatetime


class RuleSummaryFilter(BaseModel):
    credential_id: UUID


class RuleProductFilter(BaseModel):
    credential_id: UUID
    stage: TemplateStage


class RuleSummaryOut(BaseModel):
    id: UUID
    stage: TemplateStage
    name: str | None
    template_name: str
    delivery: Delivery
    enabled: bool
    all_products: bool
    product_count: int
    sent_30d: int


class StageSummaryOut(BaseModel):
    stage: TemplateStage
    products_without_rule: int


class MessageRuleSummaryOut(BaseModel):
    rules: list[RuleSummaryOut]
    stages: list[StageSummaryOut]


class RuleProductOut(BaseModel):
    id: UUID
    name: str
    pnk: str | None
    image_url: str | None
    rule_id: UUID | None
    rule_name: str | None
    has_manual: bool
