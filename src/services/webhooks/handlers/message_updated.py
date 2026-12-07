from src.events.chatwoot import MessageUpdatedEvent
from src.services.webhooks.repository import WebhookRepository


class MessageUpdatedHandler:
    MAX_SEND_ATTEMPTS = 3

    async def handle(self, event: MessageUpdatedEvent, repo: WebhookRepository) -> None:
        conversation_id = await repo.upsert_conversation(event, advance_last_message=False)
        await repo.upsert_message(event, conversation_id)
        delivery = await repo.mark_dispatch_delivery(event)
        if delivery is not None and event.is_media_error and delivery["attempts"] < self.MAX_SEND_ATTEMPTS:
            await repo.schedule_retry(dispatch_id=delivery["id"], attempt=delivery["attempts"])

        if not event.is_outbound and event.sender.phone_number:
            await repo.link_customer_by_phone(
                conversation_id=conversation_id,
                phone=event.sender.phone_number,
            )
