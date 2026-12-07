from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.core.timezones import LocalDatetime
from src.services.messaging.params import TemplateParam, placeholders


class TemplateUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    category: str = Field(min_length=1, max_length=32)
    language: str = Field(default="ro", min_length=2, max_length=8)
    body: str = Field(min_length=1)
    button_param: TemplateParam | None = Field(default=None, min_length=1, max_length=100)
    button_text: str | None = Field(default=None, min_length=1, max_length=25)
    button_url: str | None = Field(default=None, min_length=1, max_length=1000)
    second_button_text: str | None = Field(default=None, min_length=1, max_length=25)
    second_button_url: str | None = Field(default=None, min_length=1, max_length=1000)

    @model_validator(mode="after")
    def _placeholders_in_sequence(self) -> Self:
        found = placeholders(self.body)
        if found != list(range(1, len(found) + 1)):
            raise ValueError(f"body placeholders {found} are not numbered 1..{len(found)}")
        return self

    @model_validator(mode="after")
    def _button_fields_together(self) -> Self:
        button = (self.button_param, self.button_text, self.button_url)
        if any(f is None for f in button) and any(f is not None for f in button):
            raise ValueError("button_param, button_text and button_url are set together or not at all")
        return self

    @model_validator(mode="after")
    def _second_button_shares_param(self) -> Self:
        second = (self.second_button_text, self.second_button_url)
        if any(f is None for f in second) and any(f is not None for f in second):
            raise ValueError("second_button_text and second_button_url are set together or not at all")
        if self.second_button_url is not None and self.button_param is None:
            raise ValueError("a second button needs the first button's button_param")
        return self


class TemplateIn(TemplateUpdate):
    credential_id: UUID


class TemplateOut(TemplateIn):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: LocalDatetime
    updated_at: LocalDatetime
