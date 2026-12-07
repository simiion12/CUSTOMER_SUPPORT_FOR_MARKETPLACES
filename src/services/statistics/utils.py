from datetime import datetime

from sqlalchemy import DateTime, cast, func, literal, select, text
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.sql.selectable import Subquery

from src.services.statistics.schemas import Granularity


def period_bucket(column: ColumnElement, granularity: Granularity) -> ColumnElement:
    return func.date_trunc(granularity.value, column)


def period_series(period_start: datetime, period_end: datetime, granularity: Granularity) -> Subquery:
    unit = granularity.value
    start_ts = cast(literal(period_start.replace(tzinfo=None)), DateTime)
    end_ts = cast(literal(period_end.replace(tzinfo=None)), DateTime)
    series = func.generate_series(
        func.date_trunc(unit, start_ts),
        end_ts - text("interval '1 day'"),
        text(f"interval '1 {unit}'"),
    ).column_valued("g")
    return select(func.date_trunc(unit, series).label("period_start")).subquery("periods")
