from abc import abstractmethod
from typing import Any, Protocol

from pydantic import TypeAdapter
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.redis import RedisManager
from src.events.base import Event
from src.events.dispatches import DispatchRetryEvent
from src.events.event_publisher import EventPublisher
from src.events.orders import OrderCreatedEvent
from src.integrations.chatwoot.client import ChatwootClients
from src.integrations.sellup.api import MainApi
from src.services.clicks.handlers import dispatch as clicks_dispatch
from src.services.messaging.schemas import DueItem
from src.services.messaging.service import MessagingService
from src.services.syncer.handlers.orders import dispatch as orders_dispatch
from src.services.webhooks.handlers import dispatch


class Command(Protocol):
    """The worker runs every queued job in one frame, so a job only says what it does and how it is dead-lettered."""

    name: str
    payload: dict[str, Any]

    @abstractmethod
    async def execute(self, session: AsyncSession) -> None: ...


class EventCommand(Command):
    """A queued event is dead-lettered under its type and its JSON, whichever handler it is bound for."""

    def __init__(self, event: Event) -> None:
        self.name = type(event).__name__
        self.payload = event.model_dump(mode="json")


class HandleChatwootEventCommand(EventCommand):
    """Chatwoot handlers publish follow-up events, so the command carries the publisher."""

    def __init__(self, event: Event, *, publisher: EventPublisher) -> None:
        super().__init__(event)
        self._event = event
        self._publisher = publisher

    async def execute(self, session: AsyncSession) -> None:
        await dispatch(self._event, session, self._publisher)


class HandleOrderEventCommand(EventCommand):
    """A new order may be messaged right away, so the command carries the Chatwoot clients."""

    def __init__(self, event: OrderCreatedEvent, *, chatwoot: ChatwootClients) -> None:
        super().__init__(event)
        self._event = event
        self._chatwoot = chatwoot

    async def execute(self, session: AsyncSession) -> None:
        await orders_dispatch(self._event, session, self._chatwoot)


class HandleClickEventCommand(EventCommand):
    """An order answer is kept in Redis and passed on to SellUp, so the command carries both."""

    def __init__(self, event: Event, *, redis: RedisManager, main_api: MainApi) -> None:
        super().__init__(event)
        self._event = event
        self._redis = redis
        self._main_api = main_api

    async def execute(self, session: AsyncSession) -> None:
        await clicks_dispatch(self._event, session, self._redis, self._main_api)


class RetryDispatchCommand(EventCommand):
    """A retry is a fresh send of the failed dispatch, so it goes through the same messaging service."""

    def __init__(self, event: DispatchRetryEvent, *, chatwoot: ChatwootClients) -> None:
        super().__init__(event)
        self._event = event
        self._chatwoot = chatwoot

    async def execute(self, session: AsyncSession) -> None:
        await MessagingService(session, clients=self._chatwoot).retry(dispatch_id=self._event.dispatch_id)


class SendTemplateCommand(Command):
    """A due item is not an event, so it is dead-lettered under the job's own name and its dataclass JSON."""

    name = "send_template"

    def __init__(self, item: DueItem, *, chatwoot: ChatwootClients) -> None:
        self.payload = TypeAdapter(DueItem).dump_python(item, mode="json")
        self._item = item
        self._chatwoot = chatwoot

    async def execute(self, session: AsyncSession) -> None:
        await MessagingService(session, clients=self._chatwoot).send(item=self._item)
