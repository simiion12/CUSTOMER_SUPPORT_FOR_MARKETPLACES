import hashlib
from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.access import get_credential_id
from src.core.confined import run_confined
from src.core.exceptions import ConflictError, NotFoundError
from src.core.search import Search, SearchPage
from src.integrations.cdn.client import CdnClient
from src.models import MessageRule, MessageRuleProduct, MessageTemplate, Product
from src.services.message_rules.header import encode_header
from src.services.message_rules.repository import MessageRuleRepository
from src.services.message_rules.schemas import (
    MessageRuleIn,
    MessageRuleSummaryOut,
    MessageRuleUpdate,
    RuleProductFilter,
    RuleProductOut,
    RuleSummaryFilter,
)
from src.services.messaging.params import placeholders

logger = structlog.get_logger()


class MessageRuleService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._repo = MessageRuleRepository(session)

    async def list_rules(self, *, credential_ids: list[UUID]) -> list[MessageRule]:
        return await self._repo.list_for_credentials(credential_ids)

    async def get(self, *, credential_ids: list[UUID], rule_id: UUID) -> MessageRule:
        rule = await self._repo.get(rule_id)
        if rule is None or rule.credential_id not in credential_ids:
            raise NotFoundError("message rule not found")
        return rule

    async def summary(self, *, credential_ids: list[UUID], filters: RuleSummaryFilter) -> MessageRuleSummaryOut:
        credential_id = get_credential_id(credential_ids, filters.credential_id)
        return MessageRuleSummaryOut(
            rules=await self._repo.summary_rows(credential_id),
            stages=await self._repo.stage_rows(credential_id),
        )

    async def search_products(
        self, *, credential_ids: list[UUID], filters: RuleProductFilter, search: Search
    ) -> SearchPage[RuleProductOut]:
        credential_id = get_credential_id(credential_ids, filters.credential_id)
        return await self._repo.search_products(credential_id, filters.stage, search)

    async def create(self, *, credential_ids: list[UUID], data: MessageRuleIn) -> MessageRule:
        get_credential_id(credential_ids, data.credential_id)
        await self._require_own_references(data.credential_id, data)
        await self._require_free_products(data.credential_id, data, rule_id=None)
        rule = MessageRule(
            **data.model_dump(exclude={"product_ids"}),
            products=[MessageRuleProduct(product_id=product_id) for product_id in data.product_ids],
        )
        self._repo.add(rule)
        await self._session.commit()
        await self._session.refresh(rule)
        return rule

    async def update(self, *, credential_ids: list[UUID], rule_id: UUID, data: MessageRuleUpdate) -> MessageRule:
        rule = await self.get(credential_ids=credential_ids, rule_id=rule_id)
        await self._require_own_references(rule.credential_id, data)
        await self._require_free_products(rule.credential_id, data, rule_id=rule.id)
        for key, value in data.model_dump(exclude={"product_ids"}).items():
            setattr(rule, key, value)
        kept = {link.product_id: link for link in rule.products}
        rule.products = [
            kept.get(product_id) or MessageRuleProduct(product_id=product_id) for product_id in data.product_ids
        ]
        await self._session.commit()
        await self._session.refresh(rule)
        return rule

    async def set_header(
        self, *, credential_ids: list[UUID], rule_id: UUID, data: bytes, cdn: CdnClient
    ) -> MessageRule:
        """The key is the hash of the stored bytes, so the link of an image already sent keeps showing that image."""
        rule = await self.get(credential_ids=credential_ids, rule_id=rule_id)
        image = await run_confined(encode_header, data)
        key = f"templates/{hashlib.sha256(image).hexdigest()[:16]}.jpg"
        rule.media_url = await cdn.put(
            key, image, content_type="image/jpeg", cache_control="public, max-age=31536000, immutable"
        )
        await self._session.commit()
        await self._session.refresh(rule)
        logger.info("header.uploaded", rule_id=rule.id, key=key)
        return rule

    async def delete(self, *, credential_ids: list[UUID], rule_id: UUID) -> None:
        rule = await self.get(credential_ids=credential_ids, rule_id=rule_id)
        await self._repo.delete(rule)
        await self._session.commit()

    async def _require_own_references(self, credential_id: UUID, data: MessageRuleUpdate) -> None:
        template = await self._session.get(MessageTemplate, data.template_id)
        if template is None or template.credential_id != credential_id:
            raise NotFoundError(f"template {data.template_id} not found for credential {credential_id}")
        found = placeholders(template.body)
        if len(found) != len(data.body_params):
            raise ConflictError(f"template placeholders {found} do not match body_params count {len(data.body_params)}")
        owned = await self._session.scalar(
            select(func.count())
            .select_from(Product)
            .where(Product.id.in_(data.product_ids), Product.credential_id == credential_id)
        )
        if owned != len(data.product_ids):
            raise NotFoundError(f"some products not found for credential {credential_id}")

    async def _require_free_products(
        self, credential_id: UUID, data: MessageRuleUpdate, *, rule_id: UUID | None
    ) -> None:
        """An order line resolves to one rule per stage, so a product sits on one enabled allowlist of that stage."""
        if not data.enabled or data.all_products:
            return
        taken = await self._repo.count_enrolled_elsewhere(credential_id, data.stage, data.product_ids, rule_id=rule_id)
        if taken:
            raise ConflictError(f"{taken} products already belong to another enabled {data.stage} rule")
