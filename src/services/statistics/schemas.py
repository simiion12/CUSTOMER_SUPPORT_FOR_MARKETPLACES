from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, computed_field, model_validator

from src.core.enums import CallMetric, CallNoteSort, CallOutcome, SearchRefKind, StatisticsGroupBy
from src.core.search import SEARCH_REFS_LIMIT, SearchRef, SearchRefMixin, split_search_refs
from src.core.table import TableQuery
from src.core.timezones import LocalDatetime
from src.services.conversations.schemas import ProductSearchOut

CALL_KINDS = frozenset({SearchRefKind.PRODUCT, SearchRefKind.CALL_LIST, SearchRefKind.AGENT})


class Granularity(StrEnum):
    DAY = "day"
    WEEK = "week"
    MONTH = "month"


class ReportWindow(BaseModel):
    date_from: date | None = None
    date_to: date | None = None

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from must be on or before date_to")
        return self


class TimeseriesWindow(ReportWindow):
    granularity: Granularity = Granularity.DAY


@dataclass(frozen=True)
class ReportPeriod:
    start: datetime
    end: datetime
    tz: str


class ResponseRateBase(BaseModel):
    sent: int
    responded: int

    @computed_field
    @property
    def response_rate(self) -> float:
        return round(self.responded / self.sent, 4) if self.sent else 0.0


class OverviewOut(ResponseRateBase):
    skipped: int
    pending: int
    median_response_minutes: float | None
    avg_response_minutes: float | None


class TemplateResponseRateOut(ResponseRateBase):
    template_name: str
    stage: str
    median_response_minutes: float | None


class ResponseRatePointOut(ResponseRateBase):
    period: date


class DispatchFunnelRowOut(BaseModel):
    stage: str
    status: str
    count: int


class MessageVolumePointOut(BaseModel):
    period: date
    incoming: int
    outgoing: int
    template: int


class CallStatsFilter(BaseModel):
    start_date: date
    end_date: date = Field(description="Exclusive: the day after the last one counted, as SellUp sends it.")
    search_ids: list[SearchRef] = Field([], max_length=SEARCH_REFS_LIMIT)

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.start_date >= self.end_date:
            raise ValueError("start_date must be before end_date")
        return self

    @property
    def picked(self) -> dict[SearchRefKind, list[int | UUID]]:
        return split_search_refs(self.search_ids, CALL_KINDS)


class CallTableQuery(CallStatsFilter, TableQuery):
    group_by: StatisticsGroupBy
    sort_by: CallMetric = CallMetric.CALLED


class CallMetricsOut(BaseModel):
    called: int
    reached: int
    satisfied: int
    satisfied_rate: float
    will_review: int
    taps: int
    reviews: int
    called_review_rate: float
    low_ratings: int


class CallSummaryOut(CallMetricsOut):
    gift: int
    not_used_yet: int
    other: int
    unhappy: int
    reviews_synced_until: LocalDatetime | None


class CallNoteQuery(CallStatsFilter, TableQuery):
    outcomes: list[CallOutcome] = []
    sort_by: CallNoteSort = CallNoteSort.CALLED_AT


class CallNoteOut(BaseModel):
    call_id: int
    order_id: UUID
    call_list_id: UUID | None
    outcome: CallOutcome
    note: str
    agent_user_id: UUID
    called_at: LocalDatetime
    resolved_at: LocalDatetime | None


class CallTableRowOut(CallMetricsOut):
    tapped_review_rate: float
    ref: str | None
    name: str | None
    secondary: str | None
    part_number: str | None
    full_name: str | None
    image_url: str | None
    credential_id: UUID | None


class CallListSearchOut(SearchRefMixin[UUID]):
    REF_KIND = SearchRefKind.CALL_LIST
    kind: Literal[SearchRefKind.CALL_LIST] = SearchRefKind.CALL_LIST
    name: str
    credential_id: UUID
    closed_at: LocalDatetime | None


StatisticsSearchItem = Annotated[ProductSearchOut | CallListSearchOut, Field(discriminator="kind")]
