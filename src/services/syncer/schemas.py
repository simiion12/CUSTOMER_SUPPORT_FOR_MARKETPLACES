from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, field_validator

from src.core.enums import OrderStatus


class AddressPayload(BaseModel):
    country: str | None
    suburb: str | None
    city: str | None
    street: str | None


class CustomerPayload(BaseModel):
    emag_id: int
    name: str
    phone: str | None
    email: str | None
    address: AddressPayload | None

    @field_validator("phone", mode="before")
    @classmethod
    def _to_e164(cls, v: str | None) -> str | None:
        """Resolve country code on sync; RO-only for now."""
        if v is None:
            return v
        digits = "".join(ch for ch in v if ch.isdigit())
        digits = digits.removeprefix("00")
        if digits.startswith("0"):
            digits = "40" + digits[1:]
        elif not digits.startswith("40"):
            digits = "40" + digits
        return "+" + digits


class ProductPayload(BaseModel):
    emag_id: int
    pnk: str | None
    part_number: str | None
    name: str
    review_url: str | None
    image_url: str | None = None
    url: str


class OrderProductPayload(BaseModel):
    product: ProductPayload
    quantity: int
    sale_price_without_vat_per_unit: Decimal


class OrderPayload(BaseModel):
    external_id: str
    display_name: str | None
    credential_id: UUID
    order_date: datetime
    country: str | None
    currency: str
    status: OrderStatus
    needs_confirmation: bool | None = None
    customer: CustomerPayload
    order_products: list[OrderProductPayload]

    @field_validator("status", mode="before")
    @classmethod
    def coerce_status(cls, v: object) -> OrderStatus:
        if isinstance(v, int):
            return OrderStatus.from_emag(v)
        return v


class BatchOrderPayload(BaseModel):
    orders: list[OrderPayload]


class ReviewOrderPayload(BaseModel):
    external_id: str
    credential_id: UUID


class ReviewMatchPayload(BaseModel):
    credential_id: UUID
    order_count: int


class ReviewPayload(BaseModel):
    external_id: str
    pnk: str
    family_id: int | None
    offer_id: int | None
    rating: int
    title: str | None
    content: str | None
    author_name: str | None
    reviewed_at: datetime
    modified_at: datetime | None
    published_at: datetime | None
    removed_at: datetime | None
    verified_buyer: bool
    votes: int
    matches: list[ReviewMatchPayload]
    orders: list[ReviewOrderPayload]


class BatchReviewPayload(BaseModel):
    reviews: list[ReviewPayload]
