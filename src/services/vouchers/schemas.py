from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.core.timezones import LocalDatetime


class VoucherPromiseIn(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    email: str = Field(max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class VoucherPromiseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: UUID
    amount: Decimal
    currency: str
    email: str
    promised_by_user_id: UUID
    created_at: LocalDatetime
    confirmed_at: LocalDatetime | None
    confirmed_by_user_id: UUID | None
    issued_at: LocalDatetime | None
    issued_by_user_id: UUID | None


class VoucherFilter(BaseModel):
    credential_id: UUID | None = None


class IssuedVoucherFilter(VoucherFilter):
    """Issued dates are inclusive, compared on issued_at::date."""

    issued_from: date | None = None
    issued_to: date | None = None


class VoucherRowOut(VoucherPromiseOut):
    call_list_id: UUID | None
    credential_id: UUID
    order_external_id: str
    customer_name: str
