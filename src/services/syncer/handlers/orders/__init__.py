from typing import Protocol

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.events.base import Event
from src.events.orders import OrderCreatedEvent
from src.integrations.chatwoot.client import ChatwootClients
from src.services.syncer.handlers.orders.order_created import OrderCreatedHandler

logger = structlog.get_logger()


class EventHandler(Protocol):
    async def handle(self, event: Event, session: AsyncSession, chatwoot: ChatwootClients) -> None: ...


HANDLERS: dict[type[Event], EventHandler] = {
    OrderCreatedEvent: OrderCreatedHandler(),
}


async def dispatch(event: Event, session: AsyncSession, chatwoot: ChatwootClients) -> None:
    logger.info("dispatcher.handling", event_type=type(event).__name__)
    await HANDLERS[type(event)].handle(event, session, chatwoot)
