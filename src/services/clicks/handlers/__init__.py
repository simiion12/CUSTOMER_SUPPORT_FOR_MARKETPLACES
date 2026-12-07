from typing import Protocol

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.redis import RedisManager
from src.events.base import Event
from src.events.clicks import LinkClickedEvent, OrderAnsweredEvent
from src.integrations.sellup.client import MainApiClient
from src.services.clicks.handlers.link_clicked import LinkClickedHandler
from src.services.clicks.handlers.order_answered import OrderAnsweredHandler
from src.services.clicks.repository import ClickRepository

logger = structlog.get_logger()


class EventHandler(Protocol):
    async def handle(self, event: Event, repo: ClickRepository) -> None: ...


HANDLERS: dict[type[Event], EventHandler] = {
    LinkClickedEvent: LinkClickedHandler(),
    OrderAnsweredEvent: OrderAnsweredHandler(),
}


async def dispatch(event: Event, session: AsyncSession, redis: RedisManager, main_api: MainApiClient) -> None:
    logger.info("dispatcher.handling", event_type=type(event).__name__)
    await HANDLERS[type(event)].handle(event, ClickRepository(session, redis, main_api))
