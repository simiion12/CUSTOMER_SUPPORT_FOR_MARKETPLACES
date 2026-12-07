from datetime import date
from uuid import UUID

from pydantic import BaseModel

from src.core.enums import AnswerSource, ConfirmationPhase, OrderAnswer, OrderStatus
from src.core.timezones import LocalDatetime
from src.services.calls.schemas import CallListOrderCountsOut, CallListOrderFilter, CallListOrderQuery, ProductPicks


class OrderConfirmationIn(BaseModel):
    answer: OrderAnswer


class ConfirmationQuery(CallListOrderQuery):
    phase: ConfirmationPhase = ConfirmationPhase.DUE


class ConfirmationCountFilter(CallListOrderFilter):
    phase: ConfirmationPhase = ConfirmationPhase.DUE


class ConfirmationCountsOut(CallListOrderCountsOut):
    waiting: int


class AnsweredOrderFilter(ProductPicks):
    """Answered days are inclusive, compared on the answer's created_at."""

    answer: OrderAnswer | None = None
    source: AnswerSource | None = None
    answered_from: date | None = None
    answered_to: date | None = None


class AnsweredOrderOut(BaseModel):
    order_id: UUID
    order_external_id: str
    order_date: LocalDatetime
    status: OrderStatus
    customer_name: str
    phone: str
    product_name: str | None
    product_count: int
    answer: OrderAnswer
    source: AnswerSource
    agent_user_id: UUID | None
    answered_at: LocalDatetime
    changed_to: OrderAnswer | None
    changed_at: LocalDatetime | None
    note: str | None
