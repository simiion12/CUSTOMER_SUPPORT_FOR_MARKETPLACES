from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Date, Select, and_, cast, func, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from src.core.enums import Delivery, OrderStatus, TemplateStage
from src.models import (
    Credential,
    Customer,
    MessageRule,
    MessageRuleProduct,
    Order,
    OrderProduct,
    Product,
    TemplateDispatch,
)
from src.services.message_rules.repository import MessageRuleRepository
from src.services.messaging.schemas import DueItem


class DueFinder:
    """Finds due orders; DUE_GRACE_DAYS caps their age so enabling a rule never messages old history."""

    DUE_GRACE_DAYS = 3

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._rules = MessageRuleRepository(session)

    async def find_all_due(self) -> list[DueItem]:
        now = datetime.now(UTC)
        by_order: dict[UUID, DueItem] = {}
        for rule in await self._rules.enabled_scheduled():
            if not rule.is_allowed_weekday(now):
                continue
            for item in await self.find_due(rule=rule):
                by_order.setdefault(item.order_id, item)
        return list(by_order.values())

    async def find_due_for_order(self, order_id: UUID, *, stage: TemplateStage) -> DueItem | None:
        for rule in await self._rules.scheduled_for_order(order_id, stage):
            stmt = self._due_stmt(rule=rule, extra_where=[Order.id == order_id])
            row = (await self._session.execute(stmt)).mappings().first()
            if row is not None:
                return self._to_due_item(row, rule=rule)
        return None

    async def find_for_line(self, order_id: UUID, product_id: UUID, *, rule: MessageRule) -> DueItem | None:
        """A person chose this order line: schedule and order status never gate it, the allowlist gates manual rules."""
        stmt = self._lines_stmt().where(
            Order.id == order_id,
            Order.credential_id == rule.credential_id,
            Product.id == product_id,
            Customer.phone.is_not(None),
        )
        if rule.delivery == Delivery.MANUAL:
            stmt = self._enrolled(stmt, rule)
        row = (await self._session.execute(stmt)).mappings().first()
        return self._to_due_item(row, rule=rule) if row is not None else None

    async def find_due(self, *, rule: MessageRule) -> list[DueItem]:
        stmt = self._due_stmt(rule=rule)
        rows = (await self._session.execute(stmt)).mappings().all()
        return [self._to_due_item(row, rule=rule) for row in rows]

    @staticmethod
    def _to_due_item(row: Mapping[str, Any], *, rule: MessageRule) -> DueItem:
        fields = dict(row)
        quantity = fields.pop("quantity")
        extra_lines = fields.pop("extra_lines")
        return DueItem(
            **fields,
            order_summary=_order_summary(fields["product_display_name"], quantity, extra_lines),
            credential_id=rule.credential_id,
            message_rule_id=rule.id,
            template_name=rule.template.name,
            stage=rule.stage,
        )

    @staticmethod
    def _enrolled(stmt: Select, rule: MessageRule) -> Select:
        """all_products keeps the lines no sibling rule of the stage enrolls; otherwise only the rule's allowlist."""
        if rule.all_products:
            sibling = aliased(MessageRule)
            enrolled_elsewhere = (
                select(MessageRuleProduct.product_id)
                .join(sibling, sibling.id == MessageRuleProduct.message_rule_id)
                .where(
                    sibling.credential_id == rule.credential_id,
                    sibling.stage == rule.stage,
                    sibling.enabled,
                    sibling.all_products.is_(False),
                    sibling.id != rule.id,
                    MessageRuleProduct.product_id == Product.id,
                )
                .exists()
            )
            return stmt.where(~enrolled_elsewhere)
        return stmt.join(
            MessageRuleProduct,
            and_(
                MessageRuleProduct.message_rule_id == rule.id,
                MessageRuleProduct.product_id == Product.id,
            ),
        )

    @staticmethod
    def _lines_stmt() -> Select:
        sibling = aliased(OrderProduct)
        extra_lines = select(func.count() - 1).where(sibling.order_id == Order.id).scalar_subquery()
        return (
            select(
                Order.id.label("order_id"),
                Order.external_id.label("order_external_id"),
                func.coalesce(Order.display_name, Order.external_id).label("order_display_name"),
                Order.status.label("order_status"),
                Product.id.label("product_id"),
                Customer.id.label("customer_id"),
                Customer.name.label("customer_name"),
                func.coalesce(Customer.whatsapp_phone, Customer.phone).label("phone"),
                Product.name.label("product_name"),
                func.coalesce(Product.display_name, Product.name).label("product_display_name"),
                OrderProduct.quantity.label("quantity"),
                extra_lines.label("extra_lines"),
                Product.pnk.label("pnk"),
                Product.review_url.label("review_url"),
                Credential.name.label("credential_name"),
                Credential.chatwoot_inbox_id.label("chatwoot_inbox_id"),
                Credential.chatwoot_account_id.label("chatwoot_account_id"),
                Credential.storefront_url.label("storefront_url"),
            )
            .join(Customer, Order.customer_id == Customer.id)
            .join(Credential, Order.credential_id == Credential.id)
            .join(OrderProduct, OrderProduct.order_id == Order.id)
            .join(Product, OrderProduct.product_id == Product.id)
        )

    def _due_stmt(
        self,
        *,
        rule: MessageRule,
        extra_where: Sequence[ColumnElement[bool]] = (),
    ) -> Select:
        eligible_statuses = {
            TemplateStage.POST_ORDER: [OrderStatus.NEW, OrderStatus.FINALIZED, OrderStatus.PREPARED],
            TemplateStage.ORDER_CONFIRMATION: [OrderStatus.NEW],
            TemplateStage.REVIEW_REQUEST: [OrderStatus.FINALIZED, OrderStatus.PREPARED],
            TemplateStage.CALL_FOLLOWUP: [OrderStatus.FINALIZED, OrderStatus.PREPARED],
            TemplateStage.UNHAPPY: [OrderStatus.FINALIZED, OrderStatus.PREPARED],
        }
        asked_by_shop = {
            TemplateStage.POST_ORDER: true(),
            TemplateStage.ORDER_CONFIRMATION: Order.needs_confirmation.is_not(False),
            TemplateStage.REVIEW_REQUEST: true(),
            TemplateStage.CALL_FOLLOWUP: true(),
            TemplateStage.UNHAPPY: true(),
        }
        target_date = datetime.now(UTC).date() - timedelta(days=rule.day_offset)
        already_sent = (
            select(TemplateDispatch.id)
            .where(
                TemplateDispatch.order_id == Order.id,
                TemplateDispatch.stage == rule.stage,
            )
            .correlate(Order)
            .exists()
        )
        best_product_per_order = (
            func.row_number()
            .over(
                partition_by=Order.id,
                order_by=[
                    (OrderProduct.sale_price_without_vat_per_unit * OrderProduct.quantity).desc(),
                    OrderProduct.id.asc(),
                ],
            )
            .label("rn")
        )
        lines = (
            self._lines_stmt()
            .add_columns(best_product_per_order)
            .where(
                Order.credential_id == rule.credential_id,
                Customer.phone.is_not(None),
                Order.status.in_(eligible_statuses[rule.stage]),
                asked_by_shop[rule.stage],
                cast(Order.order_date, Date).between(target_date - timedelta(days=self.DUE_GRACE_DAYS), target_date),
                ~already_sent,
                *extra_where,
            )
        )
        lines = self._enrolled(lines, rule)
        ranked = lines.subquery()
        return select(*(c for c in ranked.c if c.key != "rn")).where(ranked.c.rn == 1)


def _order_summary(product_name: str, quantity: int, extra_lines: int) -> str:
    summary = f"{product_name.split(',', 1)[0]} × {quantity}"
    if extra_lines:
        summary += f" + încă {extra_lines} {'produs' if extra_lines == 1 else 'produse'}"
    return summary
