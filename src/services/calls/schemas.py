from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, field_validator

from src.core.enums import (
    AnswerSource,
    CallListFlag,
    CallListOrderSort,
    CallOutcome,
    CallPurpose,
    CallState,
    ConversationState,
    MessageStatus,
    OrderAnswer,
    OrderStatus,
    ReviewIntent,
    SearchRefKind,
    TemplateStage,
)
from src.core.search import SEARCH_REFS_LIMIT, SearchRef, SearchRefMixin, split_search_refs
from src.core.timezones import LocalDatetime
from src.services.conversations.schemas import ProductSearchOut
from src.services.vouchers.schemas import VoucherPromiseOut


class CallListUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    deadline: date | None
    assigned_user_ids: list[UUID] = Field(min_length=1)

    @field_validator("assigned_user_ids")
    @classmethod
    def _unique_assignees(cls, ids: list[UUID]) -> list[UUID]:
        return sorted(set(ids))


class ProductCap(BaseModel):
    product_id: UUID
    cap: PositiveInt


class AllProducts(BaseModel):
    mode: Literal["all"] = "all"


class OnlyProducts(BaseModel):
    mode: Literal["only"]
    product_ids: list[UUID] = Field(min_length=1)

    @field_validator("product_ids")
    @classmethod
    def _unique_products(cls, product_ids: list[UUID]) -> list[UUID]:
        if len(set(product_ids)) < len(product_ids):
            raise ValueError("each product_id once")
        return product_ids


class ExceptProducts(BaseModel):
    mode: Literal["except"]
    product_ids: list[UUID] = Field(min_length=1)


ProductSelection = Annotated[AllProducts | OnlyProducts | ExceptProducts, Field(discriminator="mode")]


class FilterSelection(BaseModel):
    mode: Literal["filter"]
    credential_id: UUID
    date_from: date
    date_to: date
    statuses: list[OrderStatus] = Field(min_length=1)
    products: ProductSelection = AllProducts()
    caps: list[ProductCap] = []
    exclude_order_ids: list[UUID] = []

    @field_validator("caps")
    @classmethod
    def _unique_caps(cls, caps: list[ProductCap]) -> list[ProductCap]:
        if len({cap.product_id for cap in caps}) < len(caps):
            raise ValueError("each product_id once")
        return caps

    @field_validator("exclude_order_ids")
    @classmethod
    def _unique_exclusions(cls, ids: list[UUID]) -> list[UUID]:
        return sorted(set(ids))

    @property
    def cap_map(self) -> dict[UUID, int]:
        return {cap.product_id: cap.cap for cap in self.caps}


class IdsSelection(BaseModel):
    mode: Literal["ids"]
    credential_id: UUID
    order_ids: list[UUID] = Field(min_length=1)

    @field_validator("order_ids")
    @classmethod
    def _unique_orders(cls, ids: list[UUID]) -> list[UUID]:
        return sorted(set(ids))


Selection = Annotated[FilterSelection | IdsSelection, Field(discriminator="mode")]


class CallListIn(CallListUpdate):
    selection: Selection


class CallListOrdersIn(BaseModel):
    selection: Selection


class FreeOrderFilter(BaseModel):
    credential_id: UUID


class OrderIdsIn(BaseModel):
    order_ids: list[UUID] = Field(min_length=1)

    @field_validator("order_ids")
    @classmethod
    def _unique_orders(cls, ids: list[UUID]) -> list[UUID]:
        return sorted(set(ids))


class AddedOrdersOut(BaseModel):
    added: int


class RemovedOrdersOut(BaseModel):
    removed: int


class LinkStatOut(BaseModel):
    stage: TemplateStage
    sent: int
    opened: int
    clicks: int


class DispatchOut(BaseModel):
    id: int
    stage: TemplateStage
    status: MessageStatus
    last_error: str | None
    triggered_by_user_id: UUID | None
    sent_at: LocalDatetime
    clicked_at: list[LocalDatetime]


class OrderConversationOut(BaseModel):
    id: int
    status: ConversationState
    last_inbound_at: LocalDatetime | None
    last_customer_message: str | None
    unanswered_count: int
    shared_with: list[str]


class CallListOut(BaseModel):
    id: UUID
    credential_id: UUID
    name: str
    deadline: date | None
    assigned_user_ids: list[UUID]
    created_by_user_id: UUID
    created_at: LocalDatetime
    closed_at: LocalDatetime | None
    order_count: int
    total_count: int
    done_count: int
    needs_response_count: int
    missed_count: int
    called_count: int
    link_stats: list[LinkStatOut]


class ClosedCallListFilter(BaseModel):
    """Closed dates are inclusive, compared on closed_at::date."""

    credential_id: UUID | None = None
    assigned_user_id: UUID | None = None
    closed_from: date | None = None
    closed_to: date | None = None


class CallUpdate(BaseModel):
    outcome: CallOutcome
    review_intent: ReviewIntent | None
    note: str | None


class CallIn(CallUpdate):
    purpose: CallPurpose
    call_list_id: UUID | None


class CallOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: UUID
    call_list_id: UUID | None
    agent_user_id: UUID
    purpose: CallPurpose
    outcome: CallOutcome
    review_intent: ReviewIntent | None
    note: str | None
    called_at: LocalDatetime
    resolved_at: LocalDatetime | None
    resolved_by_user_id: UUID | None


class OrderLineOut(BaseModel):
    product_id: UUID
    name: str
    full_name: str
    pnk: str | None
    part_number: str | None
    image_url: str | None
    url: str
    quantity: int


class ConfirmationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    answer: OrderAnswer
    source: AnswerSource
    agent_user_id: UUID | None
    answered_at: LocalDatetime = Field(validation_alias="created_at")
    changed_to: OrderAnswer | None
    changed_at: LocalDatetime | None


class CallListOrderOut(BaseModel):
    order_id: UUID
    order_external_id: str
    order_date: LocalDatetime
    status: OrderStatus
    currency: str
    customer_id: UUID
    customer_name: str
    phone: str
    whatsapp_phone: str | None
    shipping_address: str | None
    dispatches: list[DispatchOut]
    sendable_stages: list[str]
    call_count: int
    state: CallState
    call_back_at: LocalDatetime | None
    products: list[OrderLineOut]
    last_call: CallOut | None
    voucher_promise: VoucherPromiseOut | None
    conversation: OrderConversationOut | None
    confirmation: ConfirmationOut | None


class ProductPicks(BaseModel):
    search_ids: list[SearchRef] = Field([], max_length=SEARCH_REFS_LIMIT)

    @property
    def product_ids(self) -> list[UUID]:
        return split_search_refs(self.search_ids, frozenset({SearchRefKind.PRODUCT}))[SearchRefKind.PRODUCT]


class CallListOrderFilter(ProductPicks):
    state: CallState | None = None
    flags: list[CallListFlag] = []


class CallListOrderQuery(CallListOrderFilter):
    sort: CallListOrderSort = CallListOrderSort.ORDER
    desc: bool = False
    focus: UUID | None = None
    limit: int = Field(20, ge=1, le=100)
    offset: int = Field(0, ge=0)


class CallListOrdersPage(BaseModel):
    items: list[CallListOrderOut]
    total: int
    offset: int


class CallListOrderCountsOut(BaseModel):
    states: dict[CallState, int]
    total: int
    flags: dict[CallListFlag, int]


class PreviewProductOut(BaseModel):
    product_id: UUID
    name: str
    pnk: str | None
    part_number: str | None
    image_url: str | None
    url: str
    orders: int
    listed: int
    taken: int
    available: int


class PreviewOrderOut(BaseModel):
    order_id: UUID
    order_external_id: str
    order_date: LocalDatetime
    status: OrderStatus
    customer_name: str
    over_cap: bool
    products: list[OrderLineOut] = []


class ListedOrderOut(SearchRefMixin[UUID]):
    REF_KIND = SearchRefKind.ORDER
    kind: Literal[SearchRefKind.ORDER] = SearchRefKind.ORDER
    order_id: UUID
    order_external_id: str
    customer_name: str
    phone: str
    call_list_id: UUID
    call_list_name: str
    closed_at: LocalDatetime | None
    last_call_agent_user_id: UUID | None
    last_called_at: LocalDatetime | None


ListedSearchItem = Annotated[ListedOrderOut | ProductSearchOut, Field(discriminator="kind")]


class CallListPreviewOut(BaseModel):
    """total = matched - dropped - already_listed - excluded - capped; shared orders can push taken past a cap."""

    matched: int
    dropped: int
    already_listed: int
    excluded: int
    capped: int
    total: int
    product_count: int
