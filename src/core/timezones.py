from contextvars import ContextVar
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import PlainSerializer
from sqlalchemy import func
from sqlalchemy.sql.elements import ColumnElement

DEFAULT_TIMEZONE = "Europe/Bucharest"

reporting_timezone: ContextVar[str] = ContextVar("reporting_timezone", default=DEFAULT_TIMEZONE)


def wall_clock(value: datetime, tz: str) -> datetime:
    """Naive values are UTC."""
    aware = value if value.tzinfo else value.replace(tzinfo=UTC)
    return aware.astimezone(ZoneInfo(tz)).replace(tzinfo=None)


def local_midnight(day: date, tz: str) -> datetime:
    return datetime.combine(day, time.min, tzinfo=ZoneInfo(tz))


def wall_clock_sql(column: ColumnElement, tz: str) -> ColumnElement:
    if column.type.timezone:
        return func.timezone(tz, column)
    return func.timezone(tz, func.timezone("UTC", column))


def local_days_where(column: ColumnElement, date_from: date | None, date_to: date | None, tz: str) -> list:
    """Inclusive local days as UTC bounds python-side, so the column stays bare and indexable."""
    conditions = []
    if date_from is not None:
        conditions.append(column >= _utc_bound(column, date_from, tz))
    if date_to is not None:
        conditions.append(column < _utc_bound(column, date_to + timedelta(days=1), tz))
    return conditions


def _utc_bound(column: ColumnElement, day: date, tz: str) -> datetime:
    bound = local_midnight(day, tz).astimezone(UTC)
    return bound if column.type.timezone else bound.replace(tzinfo=None)


def _serialize_wall_clock(value: datetime) -> str:
    return wall_clock(value, reporting_timezone.get()).isoformat()


LocalDatetime = Annotated[datetime, PlainSerializer(_serialize_wall_clock, return_type=str, when_used="json")]
