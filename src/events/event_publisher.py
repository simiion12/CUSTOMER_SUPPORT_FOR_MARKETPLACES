from arq.connections import ArqRedis

from src.events.base import Event
from src.events.registry import EVENT_ROUTES


class EventPublisher:
    def __init__(self, arq: ArqRedis) -> None:
        self._arq = arq

    async def publish(self, event: Event) -> None:
        route = EVENT_ROUTES[type(event)]
        await self._arq.enqueue_job(
            route.job,
            event=event,
            _queue_name=route.queue,
            _job_id=route.dedupe_key(event),
            _defer_by=route.defer,
        )
