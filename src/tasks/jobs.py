from collections import Counter
from datetime import UTC, datetime
from typing import Any

from src.core.redis import RedisManager
from src.events.base import Event
from src.events.dispatches import DispatchRetryEvent
from src.events.orders import OrderCreatedEvent
from src.events.registry import BATCH_QUEUE
from src.models import DispatchRun
from src.services.conversations.repository import ConversationRepository
from src.services.messaging.due import DueFinder
from src.services.messaging.schemas import DueItem
from src.tasks.commands import (
    Command,
    HandleChatwootEventCommand,
    HandleClickEventCommand,
    HandleOrderEventCommand,
    RetryDispatchCommand,
    SendTemplateCommand,
)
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


async def run_command(ctx: dict[str, Any], command: Command) -> None:
    """Every queued job is dead-lettered, given a session and committed the same way, so that frame lives here once."""
    async with (
        dead_letter_on_failure(ctx, command.name, command.payload),
        ctx["session_factory"]() as session,
    ):
        await command.execute(session)
        await session.commit()


async def send_template(ctx: dict[str, Any], *, item: DueItem) -> None:
    await run_command(ctx, SendTemplateCommand(item, chatwoot=ctx["chatwoot"]))


async def process_chatwoot_event(
    ctx: dict[str, Any],
    *,
    event: Event,
) -> None:
    await run_command(ctx, HandleChatwootEventCommand(event, publisher=ctx["publisher"]))


async def process_order_event(
    ctx: dict[str, Any],
    *,
    event: OrderCreatedEvent,
) -> None:
    await run_command(ctx, HandleOrderEventCommand(event, chatwoot=ctx["chatwoot"]))


async def process_dispatch_retry(ctx: dict[str, Any], *, event: DispatchRetryEvent) -> None:
    await run_command(ctx, RetryDispatchCommand(event, chatwoot=ctx["chatwoot"]))


async def process_click_event(ctx: dict[str, Any], *, event: Event) -> None:
    await run_command(ctx, HandleClickEventCommand(event, redis=RedisManager(), main_api=ctx["main_api"]))
