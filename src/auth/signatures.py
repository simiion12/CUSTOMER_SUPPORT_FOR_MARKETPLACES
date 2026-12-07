import hmac
import time
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from pydantic import BaseModel

from src.core.config import settings
from src.core.dependencies import get_chatwoot
from src.core.exceptions import InvalidClickTokenError
from src.core.signing import build_signature, sign
from src.integrations.chatwoot.client import ChatwootClients
from src.services.clicks.schemas import ClickToken, OrderToken

MAX_SKEW_SECONDS = 5 * 60


def _check_signature(provided: str, expected: str, timestamp: str, body: bytes) -> bytes:
    """Fresh-timestamp + constant-time compare, or 401. Returns the body on success."""
    try:
        stale = abs(time.time() - int(timestamp)) > MAX_SKEW_SECONDS
    except ValueError:
        stale = True
    if stale or not hmac.compare_digest(expected, provided):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid signature")
    return body


class ChatwootHeaders(BaseModel):
    """Delivery id stays optional: Chatwoot never retries, so a 422 here would lose the event."""

    x_chatwoot_signature: str
    x_chatwoot_timestamp: str
    x_chatwoot_delivery: str | None = None


async def verify_chatwoot_signature(
    account_id: int,
    request: Request,
    headers: Annotated[ChatwootHeaders, Header()],
    clients: Annotated[ChatwootClients, Depends(get_chatwoot)],
) -> tuple[bytes, ChatwootHeaders]:
    if account_id not in clients:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown chatwoot account")
    body = await request.body()
    expected = sign(clients[account_id].webhook_secret, f"{headers.x_chatwoot_timestamp}.".encode() + body)
    return _check_signature(headers.x_chatwoot_signature, expected, headers.x_chatwoot_timestamp, body), headers


class AgentHeaders(BaseModel):
    x_signature: str
    x_timestamp: str


async def verify_agent_signature(
    request: Request,
    headers: Annotated[AgentHeaders, Header()],
) -> tuple[bytes, AgentHeaders]:
    body = await request.body()
    expected = build_signature(
        settings.agent_service_secret,
        request.method,
        request.url.path,
        headers.x_timestamp,
        body,
    )
    return _check_signature(headers.x_signature, expected, headers.x_timestamp, body), headers


def verify_click_token(token: str) -> ClickToken:
    parts = token.split(".")
    if len(parts) != 3 or not parts[0].isdigit():
        raise InvalidClickTokenError
    click = ClickToken(dispatch_id=int(parts[0]), pnk=parts[1])
    if not hmac.compare_digest(token, click.sign()):
        raise InvalidClickTokenError
    return click


def verify_order_token(token: str) -> OrderToken:
    payload, _, _ = token.rpartition(".")
    dispatch_id, _, storefront = payload.partition(".")
    if not dispatch_id.isdigit() or not storefront:
        raise InvalidClickTokenError
    order = OrderToken(dispatch_id=int(dispatch_id), storefront=storefront)
    if not hmac.compare_digest(token, order.sign()):
        raise InvalidClickTokenError
    return order
