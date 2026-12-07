from src.events.chatwoot import MessageCreatedEvent
from src.services.webhooks.repository import WebhookRepository


class MessageCreatedHandler:
    async def handle(self, event: MessageCreatedEvent, repo: WebhookRepository) -> None:
        conversation_id = await repo.upsert_conversation(event, advance_last_message=True)
        await repo.insert_message_if_new(event, conversation_id)

        if event.is_private:
            return
        if event.is_human_reply:
            await repo.conversations.mark_awaiting_customer(conversation_id)
        if event.is_outbound:
            return
        await repo.conversations.mark_needs_response(conversation_id)
        await repo.schedule_window_close(conversation_id=conversation_id, message_id=event.id)
        if event.sender.phone_number:
            await repo.link_customer_by_phone(
                conversation_id=conversation_id,
                phone=event.sender.phone_number,
            )
