import math
import operator
from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import ColumnElement, Select, asc, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.enums import MetricOperator, SortOrder

OPERATORS = {
    MetricOperator.EQ: operator.eq,
    MetricOperator.GT: operator.gt,
    MetricOperator.GTE: operator.ge,
    MetricOperator.LT: operator.lt,
    MetricOperator.LTE: operator.le,
}
ORDERINGS = {SortOrder.ASC: asc, SortOrder.DESC: desc}

MetricFilterTerm = Annotated[str, StringConstraints(pattern=rf"^\w+:({'|'.join(MetricOperator)}):\d+(\.\d+)?$")]


class PageMeta(BaseModel):
    page: int
    per_page: int
    total: int
    total_pages: int
    has_next: bool
    has_prev: bool


class TablePage[T](BaseModel):
    data: list[T]
    meta: PageMeta


class TableQuery(BaseModel):
    """The SellUp table contract; a table narrows sort_by to its own metric enum, which also names the filter fields."""

    metric_filters: list[MetricFilterTerm] = []
    sort_by: StrEnum
    sort_order: SortOrder = SortOrder.DESC
    page: int = Field(1, ge=1)
    per_page: int = Field(20, ge=1, le=100)

    @model_validator(mode="after")
    def _known_metrics(self) -> Self:
        metric = type(self.sort_by)
        for term in self.metric_filters:
            metric(term.partition(":")[0])
        return self

    @property
    def thresholds(self) -> list[tuple[StrEnum, MetricOperator, float]]:
        metric = type(self.sort_by)
        return [
            (metric(field), MetricOperator(op), float(value))
            for field, op, value in (term.split(":") for term in self.metric_filters)
        ]

    def having(self, metrics: dict[StrEnum, ColumnElement]) -> list[ColumnElement[bool]]:
        return [OPERATORS[op](metrics[metric], value) for metric, op, value in self.thresholds]

    async def paged[T: BaseModel](
        self, db: AsyncSession, stmt: Select, metrics: dict[StrEnum, ColumnElement], row: type[T], *tiebreak
    ) -> TablePage[T]:
        """The total rides the page as count(*) OVER (); a page past the end falls back to its own count."""
        page = (
            stmt.add_columns(func.count().over().label("total"))
            .order_by(ORDERINGS[self.sort_order](metrics[self.sort_by]), *tiebreak)
            .limit(self.per_page)
            .offset((self.page - 1) * self.per_page)
        )
        rows = list((await db.execute(page)).mappings())
        total = rows[0]["total"] if rows else await db.scalar(select(func.count()).select_from(stmt.subquery()))
        total_pages = math.ceil(total / self.per_page)
        return TablePage(
            data=[row.model_validate(item) for item in rows],
            meta=PageMeta(
                page=self.page,
                per_page=self.per_page,
                total=total,
                total_pages=total_pages,
                has_next=self.page < total_pages,
                has_prev=self.page > 1,
            ),
        )
