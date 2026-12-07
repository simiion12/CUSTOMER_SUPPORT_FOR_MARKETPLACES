from datetime import timedelta
from uuid import UUID

from sqlalchemy import ColumnElement, RowMapping, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from src.core.enums import Delivery, MessageStatus, TemplateStage
from src.core.search import Search, SearchPage
from src.models import MessageRule, MessageRuleProduct, MessageTemplate, Order, Product, TemplateDispatch
from src.services.message_rules.schemas import RuleProductOut


class MessageRuleRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._db = session

    async def enabled_scheduled(self) -> list[MessageRule]:
        stmt = (
            select(MessageRule)
            .where(MessageRule.enabled, MessageRule.delivery == Delivery.SCHEDULED)
            .order_by(MessageRule.day_offset.desc(), MessageRule.all_products, MessageRule.id)
        )
        return list((await self._db.scalars(stmt)).all())

    async def list_for_credentials(self, credential_ids: list[UUID]) -> list[MessageRule]:
        stmt = (
            select(MessageRule)
            .where(MessageRule.credential_id.in_(credential_ids))
            .order_by(MessageRule.credential_id, MessageRule.day_offset)
        )
        return list((await self._db.scalars(stmt)).all())

    async def get(self, rule_id: UUID) -> MessageRule | None:
        return await self._db.get(MessageRule, rule_id)

    async def find_for_product(self, credential_id: UUID, stage: str, product_id: UUID) -> MessageRule | None:
        """A product's own rule wins over the account's all-products rule of the same stage."""
        enrolled = (
            select(MessageRuleProduct.product_id)
            .where(MessageRuleProduct.message_rule_id == MessageRule.id, MessageRuleProduct.product_id == product_id)
            .exists()
        )
        return await self._db.scalar(
            select(MessageRule)
            .where(
                MessageRule.credential_id == credential_id,
                MessageRule.stage == stage,
                MessageRule.enabled,
                or_(MessageRule.all_products, enrolled),
            )
            .order_by(MessageRule.all_products, MessageRule.id)
            .limit(1)
        )

    async def scheduled_for_order(self, order_id: UUID, stage: TemplateStage) -> list[MessageRule]:
        stmt = (
            select(MessageRule)
            .join(Order, Order.credential_id == MessageRule.credential_id)
            .where(
                Order.id == order_id,
                MessageRule.stage == stage,
                MessageRule.enabled,
                MessageRule.delivery == Delivery.SCHEDULED,
            )
            .order_by(MessageRule.all_products, MessageRule.id)
        )
        return list((await self._db.scalars(stmt)).all())

    async def count_enrolled_elsewhere(
        self, credential_id: UUID, stage: str, product_ids: list[UUID], *, rule_id: UUID | None
    ) -> int:
        return await self._db.scalar(
            select(func.count())
            .select_from(MessageRuleProduct)
            .join(MessageRule, MessageRule.id == MessageRuleProduct.message_rule_id)
            .where(
                MessageRule.credential_id == credential_id,
                MessageRule.stage == stage,
                MessageRule.enabled,
                MessageRule.all_products.is_(False),
                MessageRule.id.is_distinct_from(rule_id),
                MessageRuleProduct.product_id.in_(product_ids),
            )
        )

    async def summary_rows(self, credential_id: UUID) -> list[RowMapping]:
        """Recent sends are counted once per (stage, product) and materialized, not walked again for every rule."""
        product_count = (
            select(func.count())
            .select_from(Product)
            .where(Product.credential_id == MessageRule.credential_id, self.holds(Product.id))
            .scalar_subquery()
        )
        recent = (
            select(TemplateDispatch.stage, TemplateDispatch.product_id, func.count().label("sent"))
            .join(Order, Order.id == TemplateDispatch.order_id)
            .where(
                Order.credential_id == credential_id,
                TemplateDispatch.status == MessageStatus.SENT,
                TemplateDispatch.sent_at >= func.timezone("UTC", func.now()) - timedelta(days=30),
            )
            .group_by(TemplateDispatch.stage, TemplateDispatch.product_id)
            .cte("recent")
            .prefix_with("MATERIALIZED")
        )
        sent_30d = (
            select(func.coalesce(func.sum(recent.c.sent), 0))
            .where(recent.c.stage == MessageRule.stage, self.holds(recent.c.product_id))
            .scalar_subquery()
        )
        stmt = (
            select(
                MessageRule.id,
                MessageRule.stage,
                MessageRule.name,
                MessageTemplate.name.label("template_name"),
                MessageRule.delivery,
                MessageRule.enabled,
                MessageRule.all_products,
                product_count.label("product_count"),
                sent_30d.label("sent_30d"),
            )
            .join(MessageTemplate, MessageTemplate.id == MessageRule.template_id)
            .where(MessageRule.credential_id == credential_id)
            .order_by(MessageRule.stage, MessageRule.id)
        )
        return list((await self._db.execute(stmt)).mappings())

    async def stage_rows(self, credential_id: UUID) -> list[RowMapping]:
        stages = select(MessageRule.stage).where(MessageRule.credential_id == credential_id).distinct().subquery()
        enrolled = (
            select(MessageRuleProduct.product_id)
            .where(MessageRuleProduct.message_rule_id == MessageRule.id, MessageRuleProduct.product_id == Product.id)
            .correlate_except(MessageRuleProduct)
            .exists()
        )
        covered = (
            select(MessageRule.id)
            .where(
                MessageRule.credential_id == credential_id,
                MessageRule.stage == stages.c.stage,
                MessageRule.enabled,
                or_(MessageRule.all_products, enrolled),
            )
            .exists()
        )
        stmt = (
            select(stages.c.stage, func.count(Product.id).filter(~covered).label("products_without_rule"))
            .outerjoin(Product, Product.credential_id == credential_id)
            .group_by(stages.c.stage)
            .order_by(stages.c.stage)
        )
        return list((await self._db.execute(stmt)).mappings())

    async def search_products(
        self, credential_id: UUID, stage: TemplateStage, search: Search
    ) -> SearchPage[RuleProductOut]:
        holder = (
            select(
                MessageRuleProduct.product_id,
                MessageRule.id.label("rule_id"),
                MessageRule.name.label("rule_name"),
            )
            .join(MessageRule, MessageRule.id == MessageRuleProduct.message_rule_id)
            .where(
                MessageRule.credential_id == credential_id,
                MessageRule.stage == stage,
                MessageRule.enabled,
                MessageRule.all_products.is_(False),
            )
            .subquery()
        )
        name = func.coalesce(Product.display_name, Product.name)
        stmt = (
            select(
                Product.id,
                name.label("name"),
                Product.pnk,
                Product.image_url,
                holder.c.rule_id,
                holder.c.rule_name,
                Product.manual_kind.is_not(None).label("has_manual"),
            )
            .outerjoin(holder, holder.c.product_id == Product.id)
            .where(Product.credential_id == credential_id)
            .order_by(name, Product.id)
        )
        stmt = search.where(stmt, Product.name, Product.display_name, Product.pnk, Product.part_number)
        return await search.page(self._db, stmt, RuleProductOut)

    @staticmethod
    def holds(product_id: ColumnElement[UUID]) -> ColumnElement[bool]:
        """A rule holds its allowlist; an all-products rule holds what no enabled sibling allowlist of the stage does."""
        sibling = aliased(MessageRule)
        own = (
            select(MessageRuleProduct.product_id)
            .where(MessageRuleProduct.message_rule_id == MessageRule.id, MessageRuleProduct.product_id == product_id)
            .correlate_except(MessageRuleProduct)
            .exists()
        )
        taken = (
            select(MessageRuleProduct.product_id)
            .join(sibling, sibling.id == MessageRuleProduct.message_rule_id)
            .where(
                sibling.credential_id == MessageRule.credential_id,
                sibling.stage == MessageRule.stage,
                sibling.enabled,
                sibling.all_products.is_(False),
                MessageRuleProduct.product_id == product_id,
            )
            .correlate_except(MessageRuleProduct, sibling)
            .exists()
        )
        return case((MessageRule.all_products, ~taken), else_=own)

    def add(self, rule: MessageRule) -> None:
        self._db.add(rule)

    async def delete(self, rule: MessageRule) -> None:
        await self._db.delete(rule)
