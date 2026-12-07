from contextlib import AsyncExitStack
from typing import Any

import structlog
from arq.connections import RedisSettings

from src.core.config import settings
from src.core.database import async_session
from src.core.logging import configure_logging
from src.core.monitoring import init_better_stack
from src.core.redis import RedisManager
from src.events.event_publisher import EventPublisher
from src.events.registry import BATCH_QUEUE
from src.integrations.factory import INTEGRATIONS

init_better_stack()
configure_logging(env=settings.environment)

logger = structlog.get_logger()


async def on_startup(ctx: dict[str, Any]) -> None:
    stack = ctx["stack"] = AsyncExitStack()
    stack.push_async_callback(RedisManager().aclose)
    ctx["session_factory"] = async_session
    ctx["max_tries"] = BatchWorkerSettings.max_tries
    integrations = INTEGRATIONS[settings.integrations]()
    stack.push_async_callback(integrations.aclose)
    async with async_session() as session:
        ctx["chatwoot"] = await integrations.create_chatwoot(session)
    ctx["main_api"] = integrations.create_main_api()
    ctx["publisher"] = EventPublisher(ctx["redis"])
    logger.info(
        "worker.started",
        env=settings.environment,
        queue=ctx.get("queue_name", "unknown"),
        integrations=settings.integrations,
    )


async def on_shutdown(ctx: dict[str, Any]) -> None:
    await ctx["stack"].aclose()
    logger.info("worker.stopped")


redis_settings = RedisSettings.from_dsn(settings.redis_url)

FUNCTIONS = [
    "src.tasks.jobs.dispatch_emitter",
    "src.tasks.jobs.send_template",
    "src.tasks.jobs.process_chatwoot_event",
    "src.tasks.jobs.process_order_event",
    "src.tasks.jobs.process_click_event",
    "src.tasks.jobs.process_dispatch_retry",
]


class BatchWorkerSettings:
    redis_settings = redis_settings
    queue_name = BATCH_QUEUE

    on_startup = on_startup
    on_shutdown = on_shutdown

    functions = FUNCTIONS

    from src.tasks.schedules import CRON_JOBS

    cron_jobs = CRON_JOBS

    max_jobs = 5
    job_timeout = 300
    keep_result = 3600
    retry_jobs = True
    max_tries = 3
