from src.events.conversations import WindowClosingEvent
from src.services.webhooks.repository import WebhookRepository


class WindowClosingHandler:
    async def handle(self, event: WindowClosingEvent, repo: WebhookRepository) -> None:
        await repo.conversations.mark_missed()
