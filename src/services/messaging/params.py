import re
from dataclasses import fields
from typing import Annotated, Self
from urllib.parse import quote

from pydantic import AfterValidator

from src.integrations.chatwoot.schemas import ProcessedParams, TemplateButton, TemplateHeader, TemplateParams
from src.models import MessageTemplate
from src.services.messaging.schemas import DueItem, TemplateMessage

BUTTON_URL_SAFE = ":/?#[]@!$&'()*+,;=-._~%"
EMAG_URL_PREFIX = "https://www.emag.ro/"
DUE_ITEM_FIELDS = frozenset(f.name for f in fields(DueItem))

# "$field" resolves against DueItem; anything else is a literal (e.g. brand name).
type TemplateParam = Annotated[str, AfterValidator(_known_field)]


class TemplateMessageBuilder:
    """Header and buttons are optional parts of a template message, so each is added as its own step."""

    def __init__(self, template: MessageTemplate, item: DueItem) -> None:
        self._template = template
        self._item = item
        self._params = ProcessedParams(body={})

    def body(self, specs: list[str]) -> Self:
        self._params.body = {str(i + 1): _resolve(spec, self._item) for i, spec in enumerate(specs)}
        return self

    def header(self, media_url: str) -> Self:
        self._params.header = TemplateHeader(media_url=media_url, media_type="image")
        return self

    def button(self, spec: str) -> Self:
        button = TemplateButton(type="url", parameter=_button_suffix(_resolve(spec, self._item)))
        self._params.buttons = [*(self._params.buttons or []), button]
        return self

    def build(self) -> TemplateMessage:
        content = self._template.render(
            order_external_id=self._item.order_external_id,
            credential_name=self._item.credential_name,
            **self._params.body,
        )
        params = TemplateParams(
            name=self._template.name,
            category=self._template.category,
            language=self._template.language,
            processed_params=self._params,
        )
        return TemplateMessage(content=content, params=params)


def button_url(template: MessageTemplate, processed: ProcessedParams) -> str | None:
    """The URL Meta assembles for the customer's button; absent until the template declares its base URL."""
    if template.button_url is None or processed.buttons is None:
        return None
    return template.button_url + processed.buttons[0].parameter


def placeholders(body: str) -> list[int]:
    return sorted({int(n) for n in re.findall(r"\{\{(\d+)\}\}", body)})


def _resolve(spec: str, item: DueItem) -> str:
    return str(getattr(item, spec[1:])) if spec.startswith("$") else spec


def _known_field(spec: str) -> str:
    if spec.startswith("$") and spec[1:] not in DUE_ITEM_FIELDS:
        raise ValueError(f"unknown DueItem field: {spec}")
    return spec


def _button_suffix(url: str) -> str:
    suffix = url.removeprefix(EMAG_URL_PREFIX)
    return quote(suffix, safe=BUTTON_URL_SAFE)
