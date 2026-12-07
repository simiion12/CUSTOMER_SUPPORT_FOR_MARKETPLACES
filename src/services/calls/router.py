from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from src.auth.cognito import (
    CallerId,
    CallsReadCredentialIds,
    CallsWriteCredentialIds,
    ManagedCredentialIds,
    ReportingTz,
    SupportManageCredentialIds,
)
from src.core.dependencies import get_call_service
from src.core.enums import SearchRefKind
from src.core.search import Search, SearchPage, SearchQuery, SearchRefs
from src.models import Call
from src.services.calls.schemas import (
    AddedOrdersOut,
    CallIn,
    CallListIn,
    CallListOrderCountsOut,
    CallListOrderFilter,
    CallListOrderOut,
    CallListOrderQuery,
    CallListOrdersIn,
    CallListOrdersPage,
    CallListOut,
    CallListPreviewOut,
    CallListUpdate,
    CallOut,
    CallUpdate,
    ClosedCallListFilter,
    FilterSelection,
    FreeOrderFilter,
    ListedSearchItem,
    OrderIdsIn,
    PreviewOrderOut,
    PreviewProductOut,
    RemovedOrdersOut,
)
from src.services.calls.service import CallService

router = APIRouter(prefix="/api", tags=["calls"])


@router.get("/call-lists", response_model=list[CallListOut])
async def list_call_lists(
    credential_ids: CallsReadCredentialIds,
    managed_credential_ids: ManagedCredentialIds,
    caller_id: CallerId,
    service: CallService = Depends(get_call_service),
) -> list[CallListOut]:
    return await service.list_lists(
        credential_ids=credential_ids, managed_credential_ids=managed_credential_ids, caller_id=caller_id
    )


@router.post("/call-lists/preview", response_model=CallListPreviewOut)
async def preview_call_list(
    filters: FilterSelection,
    credential_ids: SupportManageCredentialIds,
    tz: ReportingTz,
    service: CallService = Depends(get_call_service),
) -> CallListPreviewOut:
    return await service.preview_list(credential_ids=credential_ids, filters=filters, tz=tz)


@router.post("/call-lists/preview/products", response_model=SearchPage[PreviewProductOut])
async def search_preview_products(
    filters: FilterSelection,
    search: SearchQuery,
    credential_ids: SupportManageCredentialIds,
    tz: ReportingTz,
    service: CallService = Depends(get_call_service),
) -> SearchPage[PreviewProductOut]:
    return await service.search_preview_products(credential_ids=credential_ids, filters=filters, tz=tz, search=search)


@router.post("/call-lists/preview/orders", response_model=SearchPage[PreviewOrderOut])
async def search_preview_orders(
    filters: FilterSelection,
    search: SearchQuery,
    credential_ids: SupportManageCredentialIds,
    tz: ReportingTz,
    service: CallService = Depends(get_call_service),
) -> SearchPage[PreviewOrderOut]:
    return await service.search_preview_orders(credential_ids=credential_ids, filters=filters, tz=tz, search=search)


@router.post("/call-lists", response_model=CallListOut, status_code=status.HTTP_201_CREATED)
async def create_call_list(
    data: CallListIn,
    credential_ids: SupportManageCredentialIds,
    caller_id: CallerId,
    tz: ReportingTz,
    service: CallService = Depends(get_call_service),
) -> CallListOut:
    return await service.create_list(credential_ids=credential_ids, caller_id=caller_id, data=data, tz=tz)


@router.get("/call-lists/closed", response_model=SearchPage[CallListOut])
async def list_closed_call_lists(
    filters: Annotated[ClosedCallListFilter, Query()],
    search: SearchQuery,
    credential_ids: CallsReadCredentialIds,
    managed_credential_ids: ManagedCredentialIds,
    caller_id: CallerId,
    tz: ReportingTz,
    service: CallService = Depends(get_call_service),
) -> SearchPage[CallListOut]:
    return await service.list_closed(
        credential_ids=credential_ids,
        managed_credential_ids=managed_credential_ids,
        caller_id=caller_id,
        filters=filters,
        tz=tz,
        search=search,
    )


@router.get("/call-lists/orders/search", response_model=SearchPage[ListedSearchItem])
async def search_listed_orders(
    search: SearchQuery,
    credential_ids: CallsReadCredentialIds,
    managed_credential_ids: ManagedCredentialIds,
    caller_id: CallerId,
    service: CallService = Depends(get_call_service),
) -> SearchPage[ListedSearchItem]:
    return await service.search_listed_orders(
        credential_ids=credential_ids, managed_credential_ids=managed_credential_ids, caller_id=caller_id, search=search
    )


@router.get("/call-lists/orders/search/picks", response_model=SearchPage[ListedSearchItem])
async def get_listed_order_picks(
    credential_ids: CallsReadCredentialIds,
    managed_credential_ids: ManagedCredentialIds,
    caller_id: CallerId,
    picked: dict[SearchRefKind, list[int | UUID]] = Depends(SearchRefs(SearchRefKind.PRODUCT)),
    service: CallService = Depends(get_call_service),
) -> SearchPage[ListedSearchItem]:
    return await service.search_listed_orders(
        credential_ids=credential_ids,
        managed_credential_ids=managed_credential_ids,
        caller_id=caller_id,
        search=Search.from_refs(picked),
    )


@router.get("/call-lists/free-orders", response_model=SearchPage[PreviewOrderOut])
async def search_free_orders(
    filters: Annotated[FreeOrderFilter, Query()],
    search: SearchQuery,
    credential_ids: SupportManageCredentialIds,
    service: CallService = Depends(get_call_service),
) -> SearchPage[PreviewOrderOut]:
    return await service.search_free_orders(credential_ids=credential_ids, filters=filters, search=search)


# Declared after the literal /call-lists/* paths: the path param would otherwise capture them and 422.
@router.get("/call-lists/{call_list_id}", response_model=CallListOut)
async def get_call_list(
    call_list_id: UUID,
    credential_ids: CallsReadCredentialIds,
    managed_credential_ids: ManagedCredentialIds,
    caller_id: CallerId,
    service: CallService = Depends(get_call_service),
) -> CallListOut:
    return await service.get_list(
        credential_ids=credential_ids,
        managed_credential_ids=managed_credential_ids,
        caller_id=caller_id,
        call_list_id=call_list_id,
    )


@router.post("/call-lists/{call_list_id}/close", response_model=CallListOut)
async def close_call_list(
    call_list_id: UUID,
    credential_ids: SupportManageCredentialIds,
    caller_id: CallerId,
    service: CallService = Depends(get_call_service),
) -> CallListOut:
    return await service.close_list(credential_ids=credential_ids, caller_id=caller_id, call_list_id=call_list_id)


@router.post("/call-lists/{call_list_id}/reopen", response_model=CallListOut)
async def reopen_call_list(
    call_list_id: UUID,
    credential_ids: SupportManageCredentialIds,
    caller_id: CallerId,
    service: CallService = Depends(get_call_service),
) -> CallListOut:
    return await service.reopen_list(credential_ids=credential_ids, caller_id=caller_id, call_list_id=call_list_id)


@router.put("/call-lists/{call_list_id}", response_model=CallListOut)
async def update_call_list(
    call_list_id: UUID,
    data: CallListUpdate,
    credential_ids: SupportManageCredentialIds,
    caller_id: CallerId,
    service: CallService = Depends(get_call_service),
) -> CallListOut:
    return await service.update_list(
        credential_ids=credential_ids, caller_id=caller_id, call_list_id=call_list_id, data=data
    )


@router.delete("/call-lists/{call_list_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_call_list(
    call_list_id: UUID,
    credential_ids: SupportManageCredentialIds,
    service: CallService = Depends(get_call_service),
) -> Response:
    await service.delete_list(credential_ids=credential_ids, call_list_id=call_list_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/call-lists/{call_list_id}/orders", response_model=CallListOrdersPage)
async def list_call_list_orders(
    call_list_id: UUID,
    query: Annotated[CallListOrderQuery, Query()],
    credential_ids: CallsReadCredentialIds,
    managed_credential_ids: ManagedCredentialIds,
    caller_id: CallerId,
    service: CallService = Depends(get_call_service),
) -> CallListOrdersPage:
    return await service.list_orders(
        credential_ids=credential_ids,
        managed_credential_ids=managed_credential_ids,
        caller_id=caller_id,
        call_list_id=call_list_id,
        query=query,
    )


@router.get("/call-lists/{call_list_id}/orders/counts", response_model=CallListOrderCountsOut)
async def count_call_list_orders(
    call_list_id: UUID,
    filters: Annotated[CallListOrderFilter, Query()],
    credential_ids: CallsReadCredentialIds,
    managed_credential_ids: ManagedCredentialIds,
    caller_id: CallerId,
    service: CallService = Depends(get_call_service),
) -> CallListOrderCountsOut:
    return await service.count_orders(
        credential_ids=credential_ids,
        managed_credential_ids=managed_credential_ids,
        caller_id=caller_id,
        call_list_id=call_list_id,
        filters=filters,
    )


@router.get("/call-lists/{call_list_id}/orders/{order_id}", response_model=CallListOrderOut)
async def get_call_list_order(
    call_list_id: UUID,
    order_id: UUID,
    credential_ids: CallsReadCredentialIds,
    managed_credential_ids: ManagedCredentialIds,
    caller_id: CallerId,
    service: CallService = Depends(get_call_service),
) -> CallListOrderOut:
    return await service.get_order(
        credential_ids=credential_ids,
        managed_credential_ids=managed_credential_ids,
        caller_id=caller_id,
        call_list_id=call_list_id,
        order_id=order_id,
    )


@router.post("/call-lists/{call_list_id}/orders", response_model=AddedOrdersOut)
async def add_call_list_orders(
    call_list_id: UUID,
    data: CallListOrdersIn,
    credential_ids: SupportManageCredentialIds,
    tz: ReportingTz,
    service: CallService = Depends(get_call_service),
) -> AddedOrdersOut:
    return await service.add_orders(credential_ids=credential_ids, call_list_id=call_list_id, data=data, tz=tz)


@router.post("/call-lists/{call_list_id}/orders/remove", response_model=RemovedOrdersOut)
async def remove_call_list_orders(
    call_list_id: UUID,
    data: OrderIdsIn,
    credential_ids: SupportManageCredentialIds,
    service: CallService = Depends(get_call_service),
) -> RemovedOrdersOut:
    return await service.remove_orders(credential_ids=credential_ids, call_list_id=call_list_id, data=data)


@router.get("/orders/{order_id}/calls", response_model=list[CallOut])
async def list_order_calls(
    order_id: UUID,
    credential_ids: CallsReadCredentialIds,
    service: CallService = Depends(get_call_service),
) -> list[Call]:
    return await service.list_calls(credential_ids=credential_ids, order_id=order_id)


@router.post("/orders/{order_id}/calls", response_model=CallOut, status_code=status.HTTP_201_CREATED)
async def log_call(
    order_id: UUID,
    data: CallIn,
    credential_ids: CallsWriteCredentialIds,
    caller_id: CallerId,
    service: CallService = Depends(get_call_service),
) -> Call:
    return await service.log_call(credential_ids=credential_ids, caller_id=caller_id, order_id=order_id, data=data)


@router.patch("/calls/{call_id}", response_model=CallOut)
async def update_call(
    call_id: int,
    data: CallUpdate,
    credential_ids: CallsWriteCredentialIds,
    managed_credential_ids: ManagedCredentialIds,
    caller_id: CallerId,
    service: CallService = Depends(get_call_service),
) -> Call:
    return await service.update_call(
        credential_ids=credential_ids,
        managed_credential_ids=managed_credential_ids,
        caller_id=caller_id,
        call_id=call_id,
        data=data,
    )


@router.post("/calls/{call_id}/resolve", response_model=CallOut)
async def resolve_call(
    call_id: int,
    credential_ids: CallsWriteCredentialIds,
    caller_id: CallerId,
    service: CallService = Depends(get_call_service),
) -> Call:
    return await service.resolve_call(credential_ids=credential_ids, caller_id=caller_id, call_id=call_id)
