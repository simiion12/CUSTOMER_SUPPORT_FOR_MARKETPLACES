from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel

from src.core.enums import AnswerSource, OrderAnswer


class OrderConfirmationRequest(BaseModel):
    credential_id: UUID
    order_external_id: str
    answer: OrderAnswer
    source: AnswerSource
    agent_user_id: UUID | None
    answered_at: datetime


class ExpenseCreateRequest(BaseModel):
    name: str
    kind: str
    category: str
    subcategory: str
    type: str
    calculation_type: str
    amount: Decimal
    currency: str
    start_date: date
    credential_ids: list[UUID]
    notes: str
    source_key: str


class MainCredential(BaseModel):
    id: UUID
    display_name: str
    permissions: list[str]
    has_customer_support: bool


class MainCredentials(BaseModel):
    credentials: list[MainCredential]
    timezone: str
