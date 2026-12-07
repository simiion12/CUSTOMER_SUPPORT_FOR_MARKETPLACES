from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from src.auth.cognito import BearerToken, CallerId, CallsWriteCredentialIds, ReportingTz, SupportManageCredentialIds
from src.core.dependencies import get_voucher_service
from src.core.search import SearchPage, SearchQuery
from src.models import VoucherPromise
from src.services.vouchers.schemas import (
    IssuedVoucherFilter,
    VoucherFilter,
    VoucherPromiseIn,
    VoucherPromiseOut,
    VoucherRowOut,
)
from src.services.vouchers.service import VoucherService

router = APIRouter(prefix="/api", tags=["vouchers"])


@router.post(
    "/orders/{order_id}/voucher-promises", response_model=VoucherPromiseOut, status_code=status.HTTP_201_CREATED
)
async def promise_voucher(
    order_id: UUID,
    data: VoucherPromiseIn,
    credential_ids: CallsWriteCredentialIds,
    caller_id: CallerId,
    service: VoucherService = Depends(get_voucher_service),
) -> VoucherPromise:
    return await service.promise(credential_ids=credential_ids, caller_id=caller_id, order_id=order_id, data=data)


@router.put("/voucher-promises/{promise_id}", response_model=VoucherPromiseOut)
async def update_voucher_promise(
    promise_id: int,
    data: VoucherPromiseIn,
    credential_ids: CallsWriteCredentialIds,
    service: VoucherService = Depends(get_voucher_service),
) -> VoucherPromise:
    return await service.update(credential_ids=credential_ids, promise_id=promise_id, data=data)


@router.post("/voucher-promises/{promise_id}/confirm", response_model=VoucherPromiseOut)
async def confirm_voucher_promise(
    promise_id: int,
    credential_ids: CallsWriteCredentialIds,
    caller_id: CallerId,
    service: VoucherService = Depends(get_voucher_service),
) -> VoucherPromise:
    return await service.confirm(credential_ids=credential_ids, caller_id=caller_id, promise_id=promise_id)


@router.get("/voucher-promises", response_model=SearchPage[VoucherRowOut])
async def list_voucher_promises(
    filters: Annotated[VoucherFilter, Query()],
    search: SearchQuery,
    credential_ids: SupportManageCredentialIds,
    service: VoucherService = Depends(get_voucher_service),
) -> SearchPage[VoucherRowOut]:
    return await service.list_pending(credential_ids=credential_ids, filters=filters, search=search)


@router.get("/voucher-promises/issued", response_model=SearchPage[VoucherRowOut])
async def list_issued_voucher_promises(
    filters: Annotated[IssuedVoucherFilter, Query()],
    search: SearchQuery,
    credential_ids: SupportManageCredentialIds,
    tz: ReportingTz,
    service: VoucherService = Depends(get_voucher_service),
) -> SearchPage[VoucherRowOut]:
    return await service.list_issued(credential_ids=credential_ids, filters=filters, tz=tz, search=search)


@router.post("/voucher-promises/{promise_id}/issue", response_model=VoucherPromiseOut)
async def issue_voucher_promise(
    promise_id: int,
    credential_ids: SupportManageCredentialIds,
    caller_id: CallerId,
    token: BearerToken,
    service: VoucherService = Depends(get_voucher_service),
) -> VoucherPromise:
    return await service.issue(credential_ids=credential_ids, caller_id=caller_id, token=token, promise_id=promise_id)


@router.post("/voucher-promises/{promise_id}/unissue", response_model=VoucherPromiseOut)
async def unissue_voucher_promise(
    promise_id: int,
    credential_ids: SupportManageCredentialIds,
    token: BearerToken,
    service: VoucherService = Depends(get_voucher_service),
) -> VoucherPromise:
    return await service.unissue(credential_ids=credential_ids, token=token, promise_id=promise_id)
