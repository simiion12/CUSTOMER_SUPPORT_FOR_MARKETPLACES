from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from src.events.base import Event
from src.events.chatwoot import MessageCreatedEvent, MessageUpdatedEvent
from src.events.clicks import LinkClickedEvent, OrderAnsweredEvent
from src.events.conversations import WindowClosingEvent
from src.events.dispatches import DispatchRetryEvent
from src.events.orders import OrderCreatedEvent
from src.models import SERVICE_WINDOW

BATCH_QUEUE = "arq:batch"
CHATWOOT_JOB = "src.tasks.jobs.process_chatwoot_event"
ORDER_JOB = "src.tasks.jobs.process_order_event"
CLICK_JOB = "src.tasks.jobs.process_click_event"
RETRY_JOB = "src.tasks.jobs.process_dispatch_retry"


@dataclass(frozen=True, slots=True)
class EventRoute:
    queue: str
    job: str
    dedupe_key: Callable[[Event], str | None]
    defer: timedelta | None = None


EVENT_ROUTES: dict[type[Event], EventRoute] = {
    MessageCreatedEvent: EventRoute(
        queue=BATCH_QUEUE,
        job=CHATWOOT_JOB,
        dedupe_key=lambda e: e.dedupe_key,
    ),
    MessageUpdatedEvent: EventRoute(
        queue=BATCH_QUEUE,
        job=CHATWOOT_JOB,
        dedupe_key=lambda e: e.dedupe_key,
    ),
    WindowClosingEvent: EventRoute(
        queue=BATCH_QUEUE,
        job=CHATWOOT_JOB,
        dedupe_key=lambda e: f"window:{e.conversation_id}:{e.message_id}",
        defer=SERVICE_WINDOW,
    ),
    OrderCreatedEvent: EventRoute(
        queue=BATCH_QUEUE,
        job=ORDER_JOB,
        dedupe_key=lambda e: f"order:created:{e.order_id}",
    ),
    LinkClickedEvent: EventRoute(
        queue=BATCH_QUEUE,
        job=CLICK_JOB,
        dedupe_key=lambda e: f"click:{e.dispatch_id}:{e.clicked_at.isoformat()}",
    ),
    OrderAnsweredEvent: EventRoute(
        queue=BATCH_QUEUE,
        job=CLICK_JOB,
        dedupe_key=lambda e: f"order:answered:{e.dispatch_id}:{e.answer}",
    ),
    DispatchRetryEvent: EventRoute(
        queue=BATCH_QUEUE,
        job=RETRY_JOB,
        dedupe_key=lambda e: f"dispatch:retry:{e.dispatch_id}:{e.attempt}",
        defer=timedelta(minutes=15),
    ),
}
