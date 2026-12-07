from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, UploadFile, status

from src.auth.cognito import SupportManageCredentialIds
from src.core.dependencies import get_manual_service
from src.core.search import SearchPage, SearchQuery
from src.services.manuals.pdf import MAX_MANUAL_BYTES
from src.services.manuals.schemas import ManualCountFilter, ManualCountsOut, ManualFilter, ManualOut
from src.services.manuals.service import ManualService

router = APIRouter(prefix="/api/manuals", tags=["manuals"])


@router.get("", response_model=SearchPage[ManualOut])
async def search_manuals(
    filters: Annotated[ManualFilter, Query()],
    search: SearchQuery,
    credential_ids: SupportManageCredentialIds,
    service: ManualService = Depends(get_manual_service),
) -> SearchPage[ManualOut]:
    return await service.search(credential_ids=credential_ids, filters=filters, search=search)


@router.get("/counts", response_model=ManualCountsOut)
async def count_manuals(
    filters: Annotated[ManualCountFilter, Query()],
    credential_ids: SupportManageCredentialIds,
    service: ManualService = Depends(get_manual_service),
) -> ManualCountsOut:
    return await service.counts(credential_ids=credential_ids, filters=filters)


@router.put("/{product_id}", response_model=ManualOut)
async def upload_manual(
    product_id: UUID,
    file: UploadFile,
    credential_ids: SupportManageCredentialIds,
    service: ManualService = Depends(get_manual_service),
) -> ManualOut:
    data = await file.read(MAX_MANUAL_BYTES + 1)
    return await service.upload(credential_ids=credential_ids, product_id=product_id, data=data)


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_manual(
    product_id: UUID,
    credential_ids: SupportManageCredentialIds,
    service: ManualService = Depends(get_manual_service),
) -> Response:
    await service.delete(credential_ids=credential_ids, product_id=product_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
