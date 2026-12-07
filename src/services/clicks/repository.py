from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.redis import RedisManager
from src.events.clicks import LinkClickedEvent, OrderAnsweredEvent
from src.integrations.sellup.client import MainApiClient
from src.integrations.sellup.schemas import OrderConfirmationRequest
from src.models import LinkClick, Order, OrderConfirmation, TemplateDispatch


class ClickRepository:
    def __init__(self, session: AsyncSession, redis: RedisManager, main_api: MainApiClient) -> None:
        self._db = session
        self._redis = redis
        self._main_api = main_api

    async def add_click(self, event: LinkClickedEvent) -> None:
        self._db.add(
            LinkClick(
                dispatch_id=event.dispatch_id,
                clicked_at=event.clicked_at,
                ip=event.ip,
                user_agent=event.user_agent,
            )
        )

    async def get_dispatch_order(self, dispatch_id: int) -> Order:
        stmt = (
            select(Order)
            .join(TemplateDispatch, TemplateDispatch.order_id == Order.id)
            .where(TemplateDispatch.id == dispatch_id)
        )
        return (await self._db.execute(stmt)).scalar_one()

    async def insert_confirmation_if_new(self, order_id: UUID, event: OrderAnsweredEvent) -> bool:
        stmt = (
            pg_insert(OrderConfirmation)
            .values(
                order_id=order_id,
                dispatch_id=event.dispatch_id,
                answer=event.answer,
                source=event.source,
                agent_user_id=event.agent_user_id,
                created_at=event.answered_at,
            )
            .on_conflict_do_nothing(index_elements=["order_id"])
            .returning(OrderConfirmation.order_id)
        )
        return (await self._db.execute(stmt)).scalar_one_or_none() is not None

    async def record_changed_answer(self, order_id: UUID, event: OrderAnsweredEvent) -> None:
        """Only a tap that differs from the standing answer is a change worth showing."""
        stmt = (
            update(OrderConfirmation)
            .where(OrderConfirmation.order_id == order_id, OrderConfirmation.answer != event.answer)
            .values(changed_to=event.answer, changed_at=event.answered_at)
        )
        await self._db.execute(stmt)

    async def forward_order_answer(self, order: Order, event: OrderAnsweredEvent) -> None:
        request = OrderConfirmationRequest(
            credential_id=order.credential_id,
            order_external_id=order.external_id,
            answer=event.answer,
            source=event.source,
            agent_user_id=event.agent_user_id,
            answered_at=event.answered_at,
        )
        await self._main_api.send_order_answer(request)

    async def mark_answered(self, event: OrderAnsweredEvent) -> None:
        await self._redis.store_order_answer(event.dispatch_id, event.answer)
