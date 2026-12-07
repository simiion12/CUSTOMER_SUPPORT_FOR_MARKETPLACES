from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from src.auth.cognito import SupportManageCredentialIds
from src.core.dependencies import get_template_service
from src.models import MessageTemplate
from src.services.templates.schemas import TemplateIn, TemplateOut, TemplateUpdate
from src.services.templates.service import TemplateService

router = APIRouter(prefix="/api/templates", tags=["templates"])


@router.get("", response_model=list[TemplateOut])
async def list_templates(
    credential_ids: SupportManageCredentialIds,
    service: TemplateService = Depends(get_template_service),
) -> list[MessageTemplate]:
    return await service.list_templates(credential_ids=credential_ids)


@router.get("/{template_id}", response_model=TemplateOut)
async def get_template(
    template_id: UUID,
    credential_ids: SupportManageCredentialIds,
    service: TemplateService = Depends(get_template_service),
) -> MessageTemplate:
    return await service.get(credential_ids=credential_ids, template_id=template_id)


@router.post("", response_model=TemplateOut, status_code=status.HTTP_201_CREATED)
async def create_template(
    data: TemplateIn,
    credential_ids: SupportManageCredentialIds,
    service: TemplateService = Depends(get_template_service),
) -> MessageTemplate:
    return await service.create(credential_ids=credential_ids, data=data)


@router.put("/{template_id}", response_model=TemplateOut)
async def update_template(
    template_id: UUID,
    data: TemplateUpdate,
    credential_ids: SupportManageCredentialIds,
    service: TemplateService = Depends(get_template_service),
) -> MessageTemplate:
    return await service.update(credential_ids=credential_ids, template_id=template_id, data=data)


@router.delete("/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_template(
    template_id: UUID,
    credential_ids: SupportManageCredentialIds,
    service: TemplateService = Depends(get_template_service),
) -> Response:
    await service.delete(credential_ids=credential_ids, template_id=template_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
