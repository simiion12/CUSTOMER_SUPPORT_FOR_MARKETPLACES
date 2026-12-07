from collections.abc import Callable
from datetime import timedelta
from functools import partial
from uuid import UUID

from sqlalchemy import Select, Subquery, and_, func, not_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.enums import (
    CallPurpose,
    ConfirmationPhase,
    MessageStatus,
    OrderAnswer,
    OrderStatus,
    TemplateStage,
)
from src.core.search import Search, SearchPage
from src.core.timezones import local_days_where
from src.models import (
    Call,
    Customer,
    Order,
    OrderConfirmation,
    OrderProduct,
    Product,
    TemplateDispatch,
)
from src.services.calls.repository import CallRepository
from src.services.confirmations.schemas import AnsweredOrderFilter, AnsweredOrderOut

CONFIRMATION_GRACE = timedelta(hours=24)


class ConfirmationRepository:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def find_dispatch(self, order_id: UUID, *, credential_ids: list[UUID]) -> TemplateDispatch | None:
        stmt = (
            select(TemplateDispatch)
            .join(Order, Order.id == TemplateDispatch.order_id)
            .where(
                Order.id == order_id,
                Order.credential_id.in_(credential_ids),
                TemplateDispatch.stage == TemplateStage.ORDER_CONFIRMATION,
            )
        )
        return await self._db.scalar(stmt)

    async def find_answer(self, order_id: UUID) -> OrderAnswer | None:
        return await self._db.scalar(select(OrderConfirmation.answer).where(OrderConfirmation.order_id == order_id))

    async def count_waiting(self, credential_ids: list[UUID]) -> int:
        stmt = select(func.count()).select_from(self.open_rows(credential_ids, waiting=True))
        return (await self._db.execute(stmt)).scalar_one()

    async def search_answered(
        self, *, credential_ids: list[UUID], filters: AnsweredOrderFilter, tz: str, search: Search
    ) -> SearchPage[AnsweredOrderOut]:
        first_product = (
            select(func.coalesce(Product.display_name, Product.name).label("name"))
            .join(OrderProduct, OrderProduct.product_id == Product.id)
            .where(OrderProduct.order_id == Order.id)
            .order_by(OrderProduct.product_id)
            .limit(1)
            .lateral("first_product")
        )
        lines = select(func.count().label("n")).where(OrderProduct.order_id == Order.id).lateral("lines")
        last_call = (
            select(Call.note)
            .where(Call.order_id == Order.id, Call.purpose == CallPurpose.CONFIRMATION)
            .order_by(Call.called_at.desc(), Call.id.desc())
            .limit(1)
            .lateral("last_call")
        )
        stmt = (
            select(
                Order.id.label("order_id"),
                Order.external_id.label("order_external_id"),
                Order.order_date,
                Order.status,
                Customer.name.label("customer_name"),
                Customer.phone,
                first_product.c.name.label("product_name"),
                lines.c.n.label("product_count"),
                OrderConfirmation.answer,
                OrderConfirmation.source,
                OrderConfirmation.agent_user_id,
                OrderConfirmation.created_at.label("answered_at"),
                OrderConfirmation.changed_to,
                OrderConfirmation.changed_at,
                last_call.c.note,
            )
            .join(OrderConfirmation, OrderConfirmation.order_id == Order.id)
            .join(Customer, Customer.id == Order.customer_id)
            .outerjoin(first_product, true())
            .join(lines, true())
            .outerjoin(last_call, true())
            .where(
                Order.credential_id.in_(credential_ids),
                *local_days_where(OrderConfirmation.created_at, filters.answered_from, filters.answered_to, tz),
            )
            .order_by(OrderConfirmation.created_at.desc(), Order.id.desc())
        )
        if filters.answer is not None:
            stmt = stmt.where(OrderConfirmation.answer == filters.answer)
        if filters.source is not None:
            stmt = stmt.where(OrderConfirmation.source == filters.source)
        if filters.product_ids:
            stmt = stmt.where(CallRepository.holds(filters.product_ids))
        stmt = search.where(stmt, Customer.name, Order.external_id, extra=CallRepository.phone_match(search))
        return await search.page(self._db, stmt, AnsweredOrderOut, total=True)

    @classmethod
    def open_rows(cls, credential_ids: list[UUID], *, waiting: bool) -> Subquery:
        """Unanswered split at the grace period; a failed send skips it since the customer has nothing to tap."""
        answered = select(OrderConfirmation.order_id).where(OrderConfirmation.order_id == Order.id).exists()
        delivered = TemplateDispatch.status == MessageStatus.SENT
        grace = func.timezone("UTC", TemplateDispatch.sent_at) >= func.now() - CONFIRMATION_GRACE
        return (
            cls._dispatched(credential_ids)
            .where(
                Order.status != OrderStatus.CANCELLED,
                TemplateDispatch.status.in_([MessageStatus.SENT, MessageStatus.FAILED]),
                and_(delivered, grace) if waiting else not_(and_(delivered, grace)),
                not_(answered),
            )
            .subquery("rows")
        )

    @classmethod
    def detail_rows(cls, credential_ids: list[UUID]) -> Subquery:
        """Any order that got the confirmation message, so the panel opens waiting, due and answered rows alike."""
        return cls._dispatched(credential_ids).subquery("rows")

    @classmethod
    def _dispatched(cls, credential_ids: list[UUID]) -> Select:
        return (
            CallRepository.order_rows(CallPurpose.CONFIRMATION)
            .join(
                TemplateDispatch,
                and_(
                    TemplateDispatch.order_id == Order.id,
                    TemplateDispatch.stage == TemplateStage.ORDER_CONFIRMATION,
                ),
            )
            .where(Order.credential_id.in_(credential_ids))
        )


PHASE_ROWS: dict[ConfirmationPhase, Callable[[list[int]], Subquery]] = {
    ConfirmationPhase.WAITING: partial(ConfirmationRepository.open_rows, waiting=True),
    ConfirmationPhase.DUE: partial(ConfirmationRepository.open_rows, waiting=False),
    ConfirmationPhase.ALL: ConfirmationRepository.detail_rows,
}
