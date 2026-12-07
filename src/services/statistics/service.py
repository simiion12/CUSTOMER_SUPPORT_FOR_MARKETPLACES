from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.search import Search, SearchPage
from src.core.table import TablePage
from src.core.timezones import local_midnight
from src.services.statistics.repository import StatisticsRepository
from src.services.statistics.schemas import (
    CallNoteOut,
    CallNoteQuery,
    CallStatsFilter,
    CallSummaryOut,
    CallTableQuery,
    CallTableRowOut,
    DispatchFunnelRowOut,
    MessageVolumePointOut,
    OverviewOut,
    ReportPeriod,
    ReportWindow,
    ResponseRatePointOut,
    StatisticsSearchItem,
    TemplateResponseRateOut,
    TimeseriesWindow,
)

DEFAULT_SPAN = timedelta(days=90)


class StatisticsService:
    def __init__(self, session: AsyncSession) -> None:
        self._repo = StatisticsRepository(session)

    async def overview(self, *, credential_ids: list[UUID], window: ReportWindow, tz: str) -> OverviewOut:
        return await self._repo.overview(credential_ids=credential_ids, period=self._resolve(window, tz))

    async def template_response_rates(
        self, *, credential_ids: list[UUID], window: ReportWindow, tz: str
    ) -> list[TemplateResponseRateOut]:
        return await self._repo.template_response_rates(credential_ids=credential_ids, period=self._resolve(window, tz))

    async def response_rate_series(
        self, *, credential_ids: list[UUID], window: TimeseriesWindow, tz: str
    ) -> list[ResponseRatePointOut]:
        return await self._repo.response_rate_series(
            credential_ids=credential_ids, period=self._resolve(window, tz), granularity=window.granularity
        )

    async def dispatch_funnel(
        self, *, credential_ids: list[UUID], window: ReportWindow, tz: str
    ) -> list[DispatchFunnelRowOut]:
        return await self._repo.dispatch_funnel(credential_ids=credential_ids, period=self._resolve(window, tz))

    async def message_volume_series(
        self, *, credential_ids: list[UUID], window: TimeseriesWindow, tz: str
    ) -> list[MessageVolumePointOut]:
        return await self._repo.message_volume_series(
            credential_ids=credential_ids, period=self._resolve(window, tz), granularity=window.granularity
        )

    async def call_summary(self, *, credential_ids: list[UUID], filters: CallStatsFilter, tz: str) -> CallSummaryOut:
        row = await self._repo.call_summary(
            credential_ids=credential_ids, period=self._period(filters, tz), picked=filters.picked
        )
        return CallSummaryOut(**row)

    async def call_table(
        self, *, credential_ids: list[UUID], query: CallTableQuery, tz: str
    ) -> TablePage[CallTableRowOut]:
        return await self._repo.call_table(credential_ids=credential_ids, period=self._period(query, tz), query=query)

    async def call_notes(self, *, credential_ids: list[UUID], query: CallNoteQuery, tz: str) -> TablePage[CallNoteOut]:
        return await self._repo.call_notes(credential_ids=credential_ids, period=self._period(query, tz), query=query)

    async def search_calls(self, *, credential_ids: list[UUID], search: Search) -> SearchPage[StatisticsSearchItem]:
        return await self._repo.search_calls(credential_ids=credential_ids, search=search)

    @staticmethod
    def _period(filters: CallStatsFilter, tz: str) -> ReportPeriod:
        """end_date is already the day after the last one counted, so it is the exclusive bound as sent."""
        return ReportPeriod(
            start=local_midnight(filters.start_date, tz), end=local_midnight(filters.end_date, tz), tz=tz
        )

    @staticmethod
    def _resolve(window: ReportWindow, tz: str) -> ReportPeriod:
        end_date = window.date_to or datetime.now(ZoneInfo(tz)).date()
        start_date = window.date_from or (end_date - DEFAULT_SPAN)
        return ReportPeriod(
            start=local_midnight(start_date, tz), end=local_midnight(end_date + timedelta(days=1), tz), tz=tz
        )
