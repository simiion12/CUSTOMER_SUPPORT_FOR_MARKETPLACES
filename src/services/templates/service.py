from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.access import get_credential_id
from src.core.exceptions import ConflictError, NotFoundError
from src.models import MessageTemplate
from src.services.messaging.params import placeholders
from src.services.templates.repository import TemplateRepository
from src.services.templates.schemas import TemplateIn, TemplateUpdate


class TemplateService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._repo = TemplateRepository(session)

    async def list_templates(self, *, credential_ids: list[UUID]) -> list[MessageTemplate]:
        return await self._repo.list_for_credentials(credential_ids)

    async def get(self, *, credential_ids: list[UUID], template_id: UUID) -> MessageTemplate:
        template = await self._repo.get(template_id)
        if template is None or template.credential_id not in credential_ids:
            raise NotFoundError("template not found")
        return template

    async def create(self, *, credential_ids: list[UUID], data: TemplateIn) -> MessageTemplate:
        get_credential_id(credential_ids, data.credential_id)
        template = MessageTemplate(**data.model_dump())
        self._repo.add(template)
        await self._session.commit()
        await self._session.refresh(template)
        return template

    async def update(self, *, credential_ids: list[UUID], template_id: UUID, data: TemplateUpdate) -> MessageTemplate:
        template = await self.get(credential_ids=credential_ids, template_id=template_id)
        stale = await self._repo.count_rules_with_other_param_count(template.id, len(placeholders(data.body)))
        if stale:
            raise ConflictError(f"{stale} rules send this template with a different number of body_params")
        for key, value in data.model_dump().items():
            setattr(template, key, value)
        await self._session.commit()
        await self._session.refresh(template)
        return template

    async def delete(self, *, credential_ids: list[UUID], template_id: UUID) -> None:
        template = await self.get(credential_ids=credential_ids, template_id=template_id)
        await self._repo.delete(template)
        await self._session.commit()
