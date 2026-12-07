from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models import MessageRule, MessageTemplate


class TemplateRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._db = session

    async def list_for_credentials(self, credential_ids: list[UUID]) -> list[MessageTemplate]:
        stmt = (
            select(MessageTemplate)
            .where(MessageTemplate.credential_id.in_(credential_ids))
            .order_by(MessageTemplate.credential_id, MessageTemplate.name)
        )
        return list((await self._db.scalars(stmt)).all())

    async def get(self, template_id: UUID) -> MessageTemplate | None:
        return await self._db.get(MessageTemplate, template_id)

    async def count_rules_with_other_param_count(self, template_id: UUID, count: int) -> int:
        return await self._db.scalar(
            select(func.count())
            .select_from(MessageRule)
            .where(MessageRule.template_id == template_id, func.cardinality(MessageRule.body_params) != count)
        )

    def add(self, template: MessageTemplate) -> None:
        self._db.add(template)

    async def delete(self, template: MessageTemplate) -> None:
        await self._db.delete(template)
