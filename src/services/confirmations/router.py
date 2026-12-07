from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from src.auth.cognito import CallerId, CallsReadCredentialIds, CallsWriteCredentialIds, ReportingTz
from src.core.dependencies import get_confirmation_service
from src.core.search import SearchPage, SearchQuery
from src.services.calls.schemas import CallListOrderOut, CallListOrdersPage
from src.services.confirmations.schemas import (
    AnsweredOrderFilter,
    AnsweredOrderOut,
    ConfirmationCountFilter,
    ConfirmationCountsOut,
    ConfirmationQuery,
    OrderConfirmationIn,
)
from src.services.confirmations.service import ConfirmationService

router = APIRouter(prefix="/api", tags=["confirmations"])


@router.get("/calls/confirmations", response_model=CallListOrdersPage)
async def list_confirmations(
    query: Annotated[ConfirmationQuery, Query()],
    credential_ids: CallsReadCredentialIds,
    service: ConfirmationService = Depends(get_confirmation_service),
) -> CallListOrdersPage:
    return await service.list_queue(credential_ids=credential_ids, query=query)


@router.get("/calls/confirmations/counts", response_model=ConfirmationCountsOut)
async def count_confirmations(
    filters: Annotated[ConfirmationCountFilter, Query()],
    credential_ids: CallsReadCredentialIds,
    service: ConfirmationService = Depends(get_confirmation_service),
) -> ConfirmationCountsOut:
    return await service.count_queue(credential_ids=credential_ids, filters=filters)


@router.get("/calls/confirmations/answered", response_model=SearchPage[AnsweredOrderOut])
async def list_answered_confirmations(
    filters: Annotated[AnsweredOrderFilter, Query()],
    search: SearchQuery,
    credential_ids: CallsReadCredentialIds,
    tz: ReportingTz,
    service: ConfirmationService = Depends(get_confirmation_service),
) -> SearchPage[AnsweredOrderOut]:
    return await service.list_answered(credential_ids=credential_ids, filters=filters, tz=tz, search=search)


@router.get("/calls/confirmations/{order_id}", response_model=CallListOrderOut)
async def get_confirmation(
    order_id: UUID,
    credential_ids: CallsReadCredentialIds,
    service: ConfirmationService = Depends(get_confirmation_service),
) -> CallListOrderOut:
    return await service.get_order(credential_ids=credential_ids, order_id=order_id)


@router.post("/orders/{order_id}/confirmation", status_code=status.HTTP_202_ACCEPTED)
async def answer_confirmation(
    order_id: UUID,
    data: OrderConfirmationIn,
    credential_ids: CallsWriteCredentialIds,
    caller_id: CallerId,
    service: ConfirmationService = Depends(get_confirmation_service),
) -> Response:
    await service.answer(credential_ids=credential_ids, caller_id=caller_id, order_id=order_id, data=data)
    return Response(status_code=status.HTTP_202_ACCEPTED)
