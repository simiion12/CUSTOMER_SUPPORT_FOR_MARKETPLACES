from collections import Counter
from datetime import UTC, datetime
from typing import Any

from pydantic import TypeAdapter

from src.core.redis import get_redis_manager
from src.events.base import Event
from src.events.dispatches import DispatchRetryEvent
from src.events.orders import OrderCreatedEvent
from src.events.registry import BATCH_QUEUE
from src.models import DispatchRun
from src.services.clicks.handlers import dispatch as clicks_dispatch
from src.services.conversations.repository import ConversationRepository
from src.services.messaging.due import DueFinder
from src.services.messaging.schemas import DueItem
from src.services.messaging.service import MessagingService
from src.services.syncer.handlers.orders import dispatch as orders_dispatch
from src.services.webhooks.handlers import dispatch
from src.tasks.dlq import dead_letter_on_failure


async def dispatch_emitter(ctx: dict[str, Any]) -> None:
    async with ctx["session_factory"]() as session:
        due = await DueFinder(session).find_all_due()
        counts: Counter[str] = Counter()
        for item in due:
            await ctx["redis"].enqueue_job(
                "src.tasks.jobs.send_template",
                item=item,
                _queue_name=BATCH_QUEUE,
                _job_id=f"wa:{item.stage}:{item.order_id}:{item.product_id}",
            )
            counts[item.template_name] += 1
        await ConversationRepository(session).mark_missed()
        session.add(
            DispatchRun(
                run_date=datetime.now(UTC).date(),
                enqueued=dict(counts),
                finished_at=datetime.now(UTC).replace(tzinfo=None),
            )
        )
        await session.commit()


async def send_template(ctx: dict[str, Any], *, item: DueItem) -> None:
    async with (
        dead_letter_on_failure(ctx, "send_template", TypeAdapter(DueItem).dump_python(item, mode="json")),
        ctx["session_factory"]() as session,
    ):
        await MessagingService(session, clients=ctx["chatwoot"]).send(item=item)


async def process_chatwoot_event(
    ctx: dict[str, Any],
    *,
    event: Event,
) -> None:
    async with (
        dead_letter_on_failure(ctx, type(event).__name__, event.model_dump(mode="json")),
        ctx["session_factory"]() as session,
    ):
        await dispatch(event, session, ctx["publisher"])
        await session.commit()


async def process_order_event(
    ctx: dict[str, Any],
    *,
    event: OrderCreatedEvent,
) -> None:
    async with (
        dead_letter_on_failure(ctx, type(event).__name__, event.model_dump(mode="json")),
        ctx["session_factory"]() as session,
    ):
        await orders_dispatch(event, session, ctx["chatwoot"])
        await session.commit()


async def process_dispatch_retry(ctx: dict[str, Any], *, event: DispatchRetryEvent) -> None:
    async with (
        dead_letter_on_failure(ctx, type(event).__name__, event.model_dump(mode="json")),
        ctx["session_factory"]() as session,
    ):
        await MessagingService(session, clients=ctx["chatwoot"]).retry(dispatch_id=event.dispatch_id)


async def process_click_event(ctx: dict[str, Any], *, event: Event) -> None:
    async with (
        dead_letter_on_failure(ctx, type(event).__name__, event.model_dump(mode="json")),
        ctx["session_factory"]() as session,
    ):
        await clicks_dispatch(event, session, get_redis_manager(), ctx["main_api"])
        await session.commit()
