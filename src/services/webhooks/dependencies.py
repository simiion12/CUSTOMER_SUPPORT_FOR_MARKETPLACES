import json

from fastapi import Depends

from src.auth.signatures import ChatwootHeaders, verify_chatwoot_signature
from src.events.chatwoot import ChatwootWebhookEvent, cw_event_adapter


async def chatwoot_event(
    account_id: int,
    signed: tuple[bytes, ChatwootHeaders] = Depends(verify_chatwoot_signature),
) -> ChatwootWebhookEvent:
    """Verified bytes become a typed event once, at the edge."""
    body, headers = signed
    return cw_event_adapter.validate_python(
        json.loads(body) | {"delivery_id": headers.x_chatwoot_delivery, "account_id": account_id}
    )
