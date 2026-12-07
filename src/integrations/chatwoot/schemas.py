from typing import NamedTuple

from pydantic import BaseModel


class OutboundAttachment(NamedTuple):
    filename: str
    content: bytes
    content_type: str


class TemplateHeader(BaseModel):
    media_url: str
    media_type: str


class TemplateButton(BaseModel):
    type: str
    parameter: str


class ProcessedParams(BaseModel):
    body: dict[str, str]
    header: TemplateHeader | None = None
    buttons: list[TemplateButton] | None = None


class TemplateParams(BaseModel):
    name: str
    category: str
    language: str
    processed_params: ProcessedParams


class ChatwootConversation(BaseModel):
    id: int
