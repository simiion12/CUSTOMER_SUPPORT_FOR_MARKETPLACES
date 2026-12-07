from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.enums import AnswerSource, CallPurpose, ConfirmationPhase
from src.core.exceptions import ConflictError, NotFoundError
from src.core.search import Search, SearchPage
from src.events.clicks import OrderAnsweredEvent
from src.events.event_publisher import EventPublisher
from src.services.calls.orders import OrderRows
from src.services.calls.schemas import CallListOrderOut, CallListOrdersPage
from src.services.confirmations.repository import PHASE_ROWS, ConfirmationRepository
from src.services.confirmations.schemas import (
    AnsweredOrderFilter,
    AnsweredOrderOut,
    ConfirmationCountFilter,
    ConfirmationCountsOut,
    ConfirmationQuery,
    OrderConfirmationIn,
)


class ConfirmationService:
    def __init__(self, session: AsyncSession, *, publisher: EventPublisher) -> None:
        self._session = session
        self._publisher = publisher
        self._repo = ConfirmationRepository(session)

    async def list_queue(self, *, credential_ids: list[UUID], query: ConfirmationQuery) -> CallListOrdersPage:
        return await self._queue(credential_ids, query.phase).page(query)

    async def count_queue(
        self, *, credential_ids: list[UUID], filters: ConfirmationCountFilter
    ) -> ConfirmationCountsOut:
        counts = await self._queue(credential_ids, filters.phase).counts(filters)
        waiting = await self._repo.count_waiting(credential_ids)
        return ConfirmationCountsOut(**counts.model_dump(), waiting=waiting)

    async def list_answered(
        self, *, credential_ids: list[UUID], filters: AnsweredOrderFilter, tz: str, search: Search
    ) -> SearchPage[AnsweredOrderOut]:
        return await self._repo.search_answered(credential_ids=credential_ids, filters=filters, tz=tz, search=search)

    async def get_order(self, *, credential_ids: list[UUID], order_id: UUID) -> CallListOrderOut:
        rows = OrderRows(self._session, self._repo.detail_rows(credential_ids), CallPurpose.CONFIRMATION)
        return await rows.get(order_id)

    async def answer(
        self, *, credential_ids: list[UUID], caller_id: UUID, order_id: UUID, data: OrderConfirmationIn
    ) -> None:
        """Goes through the tap's event so the agent answer lands in SellUp and Redis by the same handler."""
        dispatch = await self._repo.find_dispatch(order_id, credential_ids=credential_ids)
        if dispatch is None:
            raise NotFoundError("order has no confirmation message")
        if (answer := await self._repo.find_answer(order_id)) is not None:
            raise ConflictError(f"order already {answer}")
        await self._publisher.publish(
            OrderAnsweredEvent(
                dispatch_id=dispatch.id,
                answer=data.answer,
                source=AnswerSource.AGENT,
                agent_user_id=caller_id,
                answered_at=datetime.now(UTC),
            )
        )

    def _queue(self, credential_ids: list[UUID], phase: ConfirmationPhase) -> OrderRows:
        return OrderRows(self._session, PHASE_ROWS[phase](credential_ids), CallPurpose.CONFIRMATION)
