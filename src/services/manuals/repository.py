from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.enums import ManualKind
from src.core.search import Search, SearchPage
from src.models import MessageRule, MessageTemplate, Product
from src.services.manuals.schemas import ManualOut
from src.services.message_rules.repository import MessageRuleRepository


class ManualRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._db = session

    async def get_product(self, product_id: UUID) -> Product | None:
        return await self._db.get(Product, product_id)

    async def search(self, credential_id: UUID, has_manual: bool | None, search: Search) -> SearchPage[ManualOut]:
        name = func.coalesce(Product.display_name, Product.name)
        stmt = (
            select(Product.id, name.label("name"), Product.pnk, Product.image_url, Product.manual_kind)
            .where(Product.credential_id == credential_id)
            .order_by(name, Product.id)
        )
        if has_manual is not None:
            stmt = stmt.where(Product.manual_kind.is_not(None) == has_manual)
        stmt = search.where(stmt, Product.name, Product.display_name, Product.pnk, Product.part_number)
        return await search.page(self._db, stmt, ManualOut)

    async def count_missing(self, credential_id: UUID) -> int:
        """Missing is a product an enabled rule sends the manual link for while no manual sits behind that link."""
        linked = (
            select(MessageRule.id)
            .join(MessageTemplate, MessageTemplate.id == MessageRule.template_id)
            .where(
                MessageRule.credential_id == credential_id,
                MessageRule.enabled,
                MessageTemplate.button_url.endswith("/m/"),
                MessageRuleRepository.holds(Product.id),
            )
            .correlate(Product)
            .exists()
        )
        return await self._db.scalar(
            select(func.count())
            .select_from(Product)
            .where(Product.credential_id == credential_id, Product.manual_kind.is_(None), linked)
        )

    async def mark(self, pnk: str, kind: ManualKind | None) -> None:
        """One file per pnk on the cdn, so every account's row of that pnk carries the same mark."""
        await self._db.execute(update(Product).where(Product.pnk == pnk).values(manual_kind=kind))
