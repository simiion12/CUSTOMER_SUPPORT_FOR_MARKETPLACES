from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from src.auth.cognito import ReportingTz, SupportCredentialIds
from src.core.dependencies import get_statistics_service
from src.core.enums import SearchRefKind
from src.core.search import Search, SearchPage, SearchQuery, SearchRefs
from src.core.table import TablePage
from src.services.statistics.schemas import (
    CALL_KINDS,
    CallNoteOut,
    CallNoteQuery,
    CallStatsFilter,
    CallSummaryOut,
    CallTableQuery,
    CallTableRowOut,
    DispatchFunnelRowOut,
    MessageVolumePointOut,
    OverviewOut,
    ReportWindow,
    ResponseRatePointOut,
    StatisticsSearchItem,
    TemplateResponseRateOut,
    TimeseriesWindow,
)
from src.services.statistics.service import StatisticsService

router = APIRouter(prefix="/api/statistics", tags=["statistics"])

ReportWindowQuery = Annotated[ReportWindow, Query()]
TimeseriesWindowQuery = Annotated[TimeseriesWindow, Query()]


@router.get("/overview", response_model=OverviewOut)
async def overview(
    credential_ids: SupportCredentialIds,
    window: ReportWindowQuery,
    tz: ReportingTz,
    service: StatisticsService = Depends(get_statistics_service),
) -> OverviewOut:
    return await service.overview(credential_ids=credential_ids, window=window, tz=tz)


@router.get("/response-rate/by-template", response_model=list[TemplateResponseRateOut])
async def response_rate_by_template(
    credential_ids: SupportCredentialIds,
    window: ReportWindowQuery,
    tz: ReportingTz,
    service: StatisticsService = Depends(get_statistics_service),
) -> list[TemplateResponseRateOut]:
    return await service.template_response_rates(credential_ids=credential_ids, window=window, tz=tz)


@router.get("/response-rate/timeseries", response_model=list[ResponseRatePointOut])
async def response_rate_timeseries(
    credential_ids: SupportCredentialIds,
    window: TimeseriesWindowQuery,
    tz: ReportingTz,
    service: StatisticsService = Depends(get_statistics_service),
) -> list[ResponseRatePointOut]:
    return await service.response_rate_series(credential_ids=credential_ids, window=window, tz=tz)


@router.get("/dispatch-funnel", response_model=list[DispatchFunnelRowOut])
async def dispatch_funnel(
    credential_ids: SupportCredentialIds,
    window: ReportWindowQuery,
    tz: ReportingTz,
    service: StatisticsService = Depends(get_statistics_service),
) -> list[DispatchFunnelRowOut]:
    return await service.dispatch_funnel(credential_ids=credential_ids, window=window, tz=tz)


@router.get("/message-volume/timeseries", response_model=list[MessageVolumePointOut])
async def message_volume_timeseries(
    credential_ids: SupportCredentialIds,
    window: TimeseriesWindowQuery,
    tz: ReportingTz,
    service: StatisticsService = Depends(get_statistics_service),
) -> list[MessageVolumePointOut]:
    return await service.message_volume_series(credential_ids=credential_ids, window=window, tz=tz)


@router.get("/summary", response_model=CallSummaryOut)
async def call_summary(
    credential_ids: SupportCredentialIds,
    filters: Annotated[CallStatsFilter, Query()],
    tz: ReportingTz,
    service: StatisticsService = Depends(get_statistics_service),
) -> CallSummaryOut:
    return await service.call_summary(credential_ids=credential_ids, filters=filters, tz=tz)


@router.get("/table", response_model=TablePage[CallTableRowOut])
async def call_table(
    credential_ids: SupportCredentialIds,
    query: Annotated[CallTableQuery, Query()],
    tz: ReportingTz,
    service: StatisticsService = Depends(get_statistics_service),
) -> TablePage[CallTableRowOut]:
    return await service.call_table(credential_ids=credential_ids, query=query, tz=tz)


@router.get("/notes", response_model=TablePage[CallNoteOut])
async def call_notes(
    credential_ids: SupportCredentialIds,
    query: Annotated[CallNoteQuery, Query()],
    tz: ReportingTz,
    service: StatisticsService = Depends(get_statistics_service),
) -> TablePage[CallNoteOut]:
    return await service.call_notes(credential_ids=credential_ids, query=query, tz=tz)


@router.get("/search", response_model=SearchPage[StatisticsSearchItem])
async def search_calls(
    credential_ids: SupportCredentialIds,
    search: SearchQuery,
    service: StatisticsService = Depends(get_statistics_service),
) -> SearchPage[StatisticsSearchItem]:
    return await service.search_calls(credential_ids=credential_ids, search=search)


@router.get("/search/picks", response_model=SearchPage[StatisticsSearchItem])
async def get_call_picks(
    credential_ids: SupportCredentialIds,
    picked: dict[SearchRefKind, list[int | UUID]] = Depends(SearchRefs(*CALL_KINDS)),
    service: StatisticsService = Depends(get_statistics_service),
) -> SearchPage[StatisticsSearchItem]:
    return await service.search_calls(credential_ids=credential_ids, search=Search.from_refs(picked))
