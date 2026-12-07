import re
from dataclasses import fields
from typing import Annotated
from urllib.parse import quote

from pydantic import AfterValidator

from src.integrations.chatwoot.schemas import ProcessedParams, TemplateButton, TemplateHeader
from src.models import MessageRule, MessageTemplate
from src.services.messaging.schemas import DueItem

BUTTON_URL_SAFE = ":/?#[]@!$&'()*+,;=-._~%"
EMAG_URL_PREFIX = "https://www.emag.ro/"
DUE_ITEM_FIELDS = frozenset(f.name for f in fields(DueItem))

# "$field" resolves against DueItem; anything else is a literal (e.g. brand name).
type TemplateParam = Annotated[str, AfterValidator(_known_field)]


def processed_params(rule: MessageRule, item: DueItem) -> ProcessedParams:
    template = rule.template
    params = ProcessedParams(body={str(i + 1): _resolve(spec, item) for i, spec in enumerate(rule.body_params)})
    if rule.media_url:
        params.header = TemplateHeader(media_url=rule.media_url, media_type="image")
    if template.button_param:
        parameter = _button_suffix(_resolve(template.button_param, item))
        params.buttons = [TemplateButton(type="url", parameter=parameter)]
        if template.second_button_url:
            params.buttons.append(TemplateButton(type="url", parameter=parameter))
    return params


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
