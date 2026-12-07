from typing import Protocol

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.events.base import Event
from src.events.chatwoot import MessageCreatedEvent, MessageUpdatedEvent
from src.events.conversations import WindowClosingEvent
from src.events.event_publisher import EventPublisher
from src.services.webhooks.handlers.message_created import MessageCreatedHandler
from src.services.webhooks.handlers.message_updated import MessageUpdatedHandler
from src.services.webhooks.handlers.window_closing import WindowClosingHandler
from src.services.webhooks.repository import WebhookRepository

logger = structlog.get_logger()


class EventHandler(Protocol):
    async def handle(self, event: Event, repo: WebhookRepository) -> None: ...


HANDLERS: dict[type[Event], EventHandler] = {
    MessageCreatedEvent: MessageCreatedHandler(),
    MessageUpdatedEvent: MessageUpdatedHandler(),
    WindowClosingEvent: WindowClosingHandler(),
}


async def dispatch(event: Event, session: AsyncSession, publisher: EventPublisher) -> None:
    logger.info("dispatcher.handling", event_type=type(event).__name__)
    await HANDLERS[type(event)].handle(event, WebhookRepository(session, publisher))
