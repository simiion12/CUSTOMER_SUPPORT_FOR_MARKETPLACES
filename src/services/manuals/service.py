from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.access import get_credential_id
from src.core.confined import run_confined
from src.core.enums import ManualKind
from src.core.exceptions import ConflictError, NotFoundError
from src.core.search import Search, SearchPage
from src.integrations.cdn.client import CdnClient
from src.models import Product
from src.services.manuals.pdf import sanitize_manual
from src.services.manuals.repository import ManualRepository
from src.services.manuals.schemas import ManualCountFilter, ManualCountsOut, ManualFilter, ManualOut

logger = structlog.get_logger()


class ManualService:
    def __init__(self, session: AsyncSession, *, cdn: CdnClient) -> None:
        self._session = session
        self._repo = ManualRepository(session)
        self._cdn = cdn

    async def search(
        self, *, credential_ids: list[UUID], filters: ManualFilter, search: Search
    ) -> SearchPage[ManualOut]:
        credential_id = get_credential_id(credential_ids, filters.credential_id)
        return await self._repo.search(credential_id, filters.has_manual, search)

    async def counts(self, *, credential_ids: list[UUID], filters: ManualCountFilter) -> ManualCountsOut:
        credential_id = get_credential_id(credential_ids, filters.credential_id)
        return ManualCountsOut(missing=await self._repo.count_missing(credential_id))

    async def upload(self, *, credential_ids: list[UUID], product_id: UUID, data: bytes) -> ManualOut:
        """Both keys get the file: sent links and printed QR codes point at either one."""
        product = await self._product(credential_ids, product_id)
        pdf = await run_confined(sanitize_manual, data)
        keys = self._keys(product.pnk)
        for key in keys:
            await self._cdn.put(key, pdf, content_type="application/pdf", cache_control="public, max-age=300")
        await self._cdn.invalidate(*keys)
        await self._repo.mark(product.pnk, ManualKind.PDF)
        await self._session.commit()
        await self._session.refresh(product)
        logger.info("manual.uploaded", product_id=product.id, pnk=product.pnk, size=len(pdf))
        return ManualOut(
            id=product.id,
            name=product.display_name or product.name,
            pnk=product.pnk,
            image_url=product.image_url,
            manual_kind=product.manual_kind,
        )

    async def delete(self, *, credential_ids: list[UUID], product_id: UUID) -> None:
        product = await self._product(credential_ids, product_id)
        keys = self._keys(product.pnk)
        for key in keys:
            await self._cdn.delete(key)
        await self._cdn.invalidate(*keys)
        await self._repo.mark(product.pnk, None)
        await self._session.commit()
        logger.info("manual.deleted", product_id=product.id, pnk=product.pnk)

    async def _product(self, credential_ids: list[UUID], product_id: UUID) -> Product:
        """A staff-made html manual sits behind printed QR codes, so Settings never replaces or removes it."""
        product = await self._repo.get_product(product_id)
        if product is None or product.credential_id not in credential_ids:
            raise NotFoundError("product not found")
        if product.pnk is None:
            raise ConflictError("product has no product code, so no manual link can point at it")
        if product.manual_kind == ManualKind.HTML:
            raise ConflictError("this product has an interactive manual managed by SellUp")
        return product

    @staticmethod
    def _keys(pnk: str) -> tuple[str, str]:
        return f"manuals/{pnk}", f"manuals/{pnk}.pdf"
