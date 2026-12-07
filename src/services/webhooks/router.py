from fastapi import APIRouter, Depends

from src.core.dependencies import get_publisher
from src.events.chatwoot import ChatwootWebhookEvent
from src.events.event_publisher import EventPublisher
from src.services.webhooks.dependencies import chatwoot_event

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post("/chatwoot/{account_id}", status_code=200)
async def chatwoot_webhook(
    event: ChatwootWebhookEvent = Depends(chatwoot_event),
    publisher: EventPublisher = Depends(get_publisher),
) -> dict[str, str]:
    await publisher.publish(event)
    return {"status": "ok"}
