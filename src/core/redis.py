import json
from uuid import UUID

from arq.connections import ArqRedis
from redis.asyncio import Redis

from src.core.config import settings

redis_client: Redis = Redis.from_url(settings.redis_url, decode_responses=True)


async def create_arq_redis() -> ArqRedis:
    return await ArqRedis.from_url(settings.redis_url)


class RedisManager:
    OUTBOUND_SEND_TTL = 600
    OUTBOUND_SEND_PREFIX = "outbound:send:"
    MAIN_CREDENTIALS_TTL = 30
    MAIN_CREDENTIALS_PREFIX = "main:credentials:"
    MAIN_SCOPE_PREFIX = "main:scope:"
    ORDER_ANSWER_TTL = 30 * 24 * 3600
    ORDER_ANSWER_PREFIX = "oc:"

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def claim_outbound_send(self, idempotency_key: str) -> bool:
        claimed = await self._redis.set(
            self.OUTBOUND_SEND_PREFIX + idempotency_key, "1", nx=True, ex=self.OUTBOUND_SEND_TTL
        )
        return bool(claimed)

    async def release_outbound_send(self, idempotency_key: str) -> None:
        await self._redis.delete(self.OUTBOUND_SEND_PREFIX + idempotency_key)

    async def find_main_credentials(
        self, user_id: UUID, organization_id: UUID | None, group_id: UUID | None
    ) -> dict | None:
        cached = await self._redis.get(f"{self.MAIN_CREDENTIALS_PREFIX}{user_id}:{organization_id}:{group_id}")
        return None if cached is None else json.loads(cached)

    async def store_main_credentials(
        self, user_id: UUID, organization_id: UUID | None, group_id: UUID | None, body: dict
    ) -> None:
        await self._redis.set(
            f"{self.MAIN_CREDENTIALS_PREFIX}{user_id}:{organization_id}:{group_id}",
            json.dumps(body),
            ex=self.MAIN_CREDENTIALS_TTL,
        )

    async def find_main_scope(self, user_id: UUID, client: str | None, accounts: list[str] | None) -> dict | None:
        cached = await self._redis.get(f"{self.MAIN_SCOPE_PREFIX}{user_id}:{client}:{accounts}")
        return None if cached is None else json.loads(cached)

    async def store_main_scope(self, user_id: UUID, client: str | None, accounts: list[str] | None, body: dict) -> None:
        await self._redis.set(
            f"{self.MAIN_SCOPE_PREFIX}{user_id}:{client}:{accounts}", json.dumps(body), ex=self.MAIN_CREDENTIALS_TTL
        )

    async def find_order_answer(self, dispatch_id: int) -> str | None:
        return await self._redis.get(f"{self.ORDER_ANSWER_PREFIX}{dispatch_id}")

    async def store_order_answer(self, dispatch_id: int, answer: str) -> None:
        await self._redis.set(f"{self.ORDER_ANSWER_PREFIX}{dispatch_id}", answer, ex=self.ORDER_ANSWER_TTL)


def get_redis_manager() -> RedisManager:
    return RedisManager(redis_client)
