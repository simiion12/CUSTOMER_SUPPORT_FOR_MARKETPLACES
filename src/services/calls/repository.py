from collections import defaultdict
from datetime import timedelta
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    RowMapping,
    Select,
    Subquery,
    and_,
    any_,
    case,
    delete,
    false,
    func,
    insert,
    literal,
    literal_column,
    not_,
    or_,
    select,
    true,
)
from sqlalchemy.dialects.postgresql import JSON, aggregate_order_by, distinct_on
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from src.core.enums import (
    CallListFlag,
    CallListOrderSort,
    CallOutcome,
    CallPurpose,
    CallState,
    ConversationState,
    MessageStatus,
    SearchRefKind,
    TemplateStage,
)
from src.core.search import Search, SearchPage
from src.core.timezones import local_days_where
from src.models import (
    Address,
    Call,
    CallList,
    CallListOrder,
    Conversation,
    Credential,
    Customer,
    LinkClick,
    MessageRule,
    Order,
    OrderConfirmation,
    OrderProduct,
    Product,
    TemplateDispatch,
    VoucherPromise,
)
from src.services.calls.schemas import (
    CallListOrderFilter,
    CallListOrderQuery,
    CallListOut,
    ClosedCallListFilter,
    ExceptProducts,
    FilterSelection,
    IdsSelection,
    ListedSearchItem,
    OnlyProducts,
    PreviewOrderOut,
    PreviewProductOut,
    Selection,
)
from src.services.conversations.queries import last_customer_message, shared_with, thread_of, unanswered_count

MAX_ATTEMPTS = 2
COOLDOWN_MINUTES = 120
RETRY_OUTCOMES = [CallOutcome.UNREACHABLE, CallOutcome.NOT_USED_YET]


class CallRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._db = session

    def add(self, row: CallList | Call) -> None:
        self._db.add(row)

    async def get_list(self, call_list_id: UUID) -> CallList | None:
        return await self._db.get(CallList, call_list_id)

    async def delete_list(self, call_list: CallList) -> None:
        await self._db.delete(call_list)

    async def has_calls(self, call_list_id: UUID) -> bool:
        return await self._db.scalar(select(select(Call.id).where(Call.call_list_id == call_list_id).exists()))

    async def freeze_orders(self, call_list_id: UUID, credential_id: UUID, selection: Selection, tz: str) -> int:
        """Orders in an open list are left out, so two agents never call the same customer about one order at once."""
        orders = self._selected(credential_id, selection, tz).add_columns(literal(call_list_id))
        result = await self._db.execute(insert(CallListOrder).from_select(["order_id", "call_list_id"], orders))
        return result.rowcount

    async def remove_orders(self, call_list_id: UUID, order_ids: list[UUID]) -> int:
        result = await self._db.execute(
            delete(CallListOrder).where(
                CallListOrder.call_list_id == call_list_id, CallListOrder.order_id.in_(order_ids)
            )
        )
        return result.rowcount

    async def preview_counts(self, credential_id: UUID, filters: FilterSelection, tz: str) -> RowMapping:
        kept = self._kept(filters)
        excluded = and_(kept, not_(self._listed()), Order.id.in_(filters.exclude_order_ids))
        stmt = self._matched(credential_id, filters, tz).with_only_columns(
            func.count().label("matched"),
            func.count().filter(not_(kept)).label("dropped"),
            func.count().filter(and_(kept, self._listed())).label("already_listed"),
            func.count().filter(excluded).label("excluded"),
        )
        return (await self._db.execute(stmt)).mappings().one()

    async def count_pending(self, credential_id: UUID, filters: FilterSelection, tz: str) -> int:
        return await self._db.scalar(
            select(func.count()).select_from(self._pending(credential_id, filters, tz).subquery())
        )

    async def search_products(
        self, credential_id: UUID, filters: FilterSelection, tz: str, search: Search
    ) -> SearchPage[PreviewProductOut]:
        stmt = search.where(
            self._product_counts(credential_id, filters, tz),
            Product.name,
            Product.display_name,
            Product.pnk,
            Product.part_number,
        )
        return await search.page(self._db, stmt, PreviewProductOut)

    async def count_products(self, credential_id: UUID, filters: FilterSelection, tz: str) -> int:
        counted = self._product_counts(credential_id, filters, tz).order_by(None).subquery()
        return await self._db.scalar(select(func.count()).select_from(counted))

    async def search_orders(
        self, credential_id: UUID, filters: FilterSelection, tz: str, search: Search
    ) -> SearchPage[PreviewOrderOut]:
        """Excluded orders stay in the page so the manager can tick them again."""
        free = self._matched(credential_id, filters, tz).where(self._kept(filters), not_(self._listed())).subquery()
        pending = self._pending(credential_id, filters, tz).subquery()
        over_cap = and_(pending.c.id.is_(None), Order.id.not_in(filters.exclude_order_ids))
        stmt = (
            select(
                Order.id.label("order_id"),
                Order.external_id.label("order_external_id"),
                Order.order_date,
                Order.status,
                Customer.name.label("customer_name"),
                over_cap.label("over_cap"),
            )
            .join(free, free.c.id == Order.id)
            .outerjoin(pending, pending.c.id == Order.id)
            .join(Customer, Customer.id == Order.customer_id)
        )
        stmt = search.where(stmt, Customer.name, Order.external_id).order_by(Order.order_date, Order.id)
        return await search.page(self._db, stmt, PreviewOrderOut)

    async def search_free_orders(self, credential_id: UUID, search: Search) -> SearchPage[PreviewOrderOut]:
        stmt = (
            select(
                Order.id.label("order_id"),
                Order.external_id.label("order_external_id"),
                Order.order_date,
                Order.status,
                Customer.name.label("customer_name"),
                false().label("over_cap"),
            )
            .join(Customer, Customer.id == Order.customer_id)
            .where(Order.credential_id == credential_id, not_(self._listed()))
        )
        stmt = search.where(stmt, Customer.name, Order.external_id)
        return await search.page(self._db, stmt.order_by(Order.order_date.desc(), Order.id.desc()), PreviewOrderOut)

    async def list_summaries(
        self, *, credential_ids: list[UUID], managed_credential_ids: list[UUID], caller_id: UUID
    ) -> list[RowMapping]:
        stmt = (
            self._summary_stmt()
            .where(self._visible(credential_ids, managed_credential_ids, caller_id), CallList.closed_at.is_(None))
            .order_by(CallList.created_at.desc())
        )
        return list((await self._db.execute(stmt)).mappings().all())

    async def search_closed(
        self,
        *,
        credential_ids: list[UUID],
        managed_credential_ids: list[UUID],
        caller_id: UUID,
        filters: ClosedCallListFilter,
        tz: str,
        search: Search,
    ) -> SearchPage[CallListOut]:
        stmt = self._summary_stmt().where(
            self._visible(credential_ids, managed_credential_ids, caller_id),
            CallList.closed_at.is_not(None),
            *local_days_where(CallList.closed_at, filters.closed_from, filters.closed_to, tz),
        )
        if filters.assigned_user_id is not None:
            stmt = stmt.where(filters.assigned_user_id == any_(CallList.assigned_user_ids))
        stmt = search.where(stmt, CallList.name).order_by(CallList.closed_at.desc(), CallList.id.desc())
        return await search.page(self._db, stmt, CallListOut, total=True)

    async def search_listed_orders(
        self, *, credential_ids: list[UUID], managed_credential_ids: list[UUID], caller_id: UUID, search: Search
    ) -> SearchPage[ListedSearchItem]:
        """Orders before products; a product shows only when a list the caller sees holds it."""
        visible = self._visible(credential_ids, managed_credential_ids, caller_id)
        last_call = (
            select(Call.agent_user_id, Call.called_at)
            .where(Call.order_id == Order.id)
            .order_by(Call.called_at.desc(), Call.id.desc())
            .limit(1)
            .lateral("last_call")
        )
        orders = (
            select(
                Order.id,
                Order.id.label("order_id"),
                Order.external_id.label("order_external_id"),
                Customer.name.label("customer_name"),
                Customer.phone,
                CallList.id.label("call_list_id"),
                CallList.name.label("call_list_name"),
                CallList.closed_at,
                last_call.c.agent_user_id.label("last_call_agent_user_id"),
                last_call.c.called_at.label("last_called_at"),
            )
            .join(CallListOrder, CallListOrder.order_id == Order.id)
            .join(CallList, CallList.id == CallListOrder.call_list_id)
            .join(Customer, Customer.id == Order.customer_id)
            .outerjoin(last_call, true())
            .where(visible)
        )
        orders = search.where(orders, Customer.name, Order.external_id, extra=self.phone_match(search))
        on_list = (
            select(OrderProduct.id)
            .join(CallListOrder, CallListOrder.order_id == OrderProduct.order_id)
            .join(CallList, CallList.id == CallListOrder.call_list_id)
            .where(OrderProduct.product_id == Product.id, visible)
            .correlate(Product)
            .exists()
        )
        return await search.mixed(
            self._db,
            SearchPage[ListedSearchItem],
            search.ranked(
                orders,
                SearchRefKind.ORDER,
                CallList.closed_at.is_not(None),
                Order.order_date.desc(),
                Order.id.desc(),
                CallList.created_at.desc(),
            ),
            search.products(on_list),
        )

    @staticmethod
    def phone_match(search: Search) -> list[ColumnElement[bool]]:
        digits = "".join(ch for ch in search.q if ch.isdigit())
        return [func.regexp_replace(Customer.phone, r"\D", "", "g").like(f"%{digits}%")] if len(digits) >= 3 else []

    async def find_summary(
        self,
        call_list_id: UUID,
        *,
        credential_ids: list[UUID],
        managed_credential_ids: list[UUID],
        caller_id: UUID,
    ) -> RowMapping | None:
        stmt = self._summary_stmt().where(
            CallList.id == call_list_id, self._visible(credential_ids, managed_credential_ids, caller_id)
        )
        return (await self._db.execute(stmt)).mappings().first()

    async def locate_orders(self, rows: Subquery, query: CallListOrderQuery) -> RowMapping:
        """Total and the focus order's 1-based position in one pass, ranked with the page's own ordering."""
        ranked = (
            select(rows.c.order_id, func.row_number().over(order_by=self._order_by(rows, query)).label("position"))
            .select_from(rows)
            .join(Order, Order.id == rows.c.order_id)
            .where(*self._matches(rows, query))
            .subquery()
        )
        stmt = select(
            func.count().label("total"),
            func.max(ranked.c.position).filter(ranked.c.order_id == query.focus).label("position"),
        )
        return (await self._db.execute(stmt)).mappings().one()

    async def list_orders(self, rows: Subquery, query: CallListOrderQuery, *, offset: int) -> list[RowMapping]:
        stmt = (
            self._order_stmt(rows)
            .where(*self._matches(rows, query))
            .order_by(*self._order_by(rows, query))
            .limit(query.limit)
            .offset(offset)
        )
        return list((await self._db.execute(stmt)).mappings().all())

    async def find_order_row(self, rows: Subquery, order_id: UUID) -> RowMapping | None:
        stmt = self._order_stmt(rows).where(rows.c.order_id == order_id)
        return (await self._db.execute(stmt)).mappings().first()

    async def count_orders(self, rows: Subquery, filters: CallListOrderFilter) -> RowMapping:
        in_state = [rows.c.state == filters.state] if filters.state is not None else []
        flagged = [rows.c[flag] for flag in filters.flags]
        states = (func.count().filter(rows.c.state == state, *flagged).label(state) for state in CallState)
        total = func.count().filter(*flagged).label("total")
        flags = (
            func.count()
            .filter(*in_state, rows.c[flag], *(rows.c[other] for other in filters.flags if other != flag))
            .label(flag)
            for flag in CallListFlag
        )
        stmt = select(*states, total, *flags).select_from(rows).where(*self._picked(rows, filters))
        return (await self._db.execute(stmt)).mappings().one()

    async def lines_by_order(self, order_ids: list[UUID]) -> dict[UUID, list[RowMapping]]:
        stmt = (
            select(
                OrderProduct.order_id,
                Product.id.label("product_id"),
                func.coalesce(Product.display_name, Product.name).label("name"),
                Product.name.label("full_name"),
                Product.pnk,
                Product.part_number,
                Product.image_url,
                Product.url,
                OrderProduct.quantity,
            )
            .join(Product, Product.id == OrderProduct.product_id)
            .where(OrderProduct.order_id.in_(order_ids))
            .order_by(OrderProduct.id)
        )
        return await self._grouped(stmt)

    async def dispatches_by_order(self, order_ids: list[UUID]) -> dict[UUID, list[RowMapping]]:
        clicked_at = func.array(
            select(LinkClick.clicked_at)
            .where(LinkClick.dispatch_id == TemplateDispatch.id)
            .order_by(LinkClick.clicked_at)
            .scalar_subquery()
        )
        stmt = (
            select(
                TemplateDispatch.order_id,
                TemplateDispatch.id,
                TemplateDispatch.stage,
                TemplateDispatch.status,
                TemplateDispatch.last_error,
                TemplateDispatch.triggered_by_user_id,
                TemplateDispatch.sent_at,
                clicked_at.label("clicked_at"),
            )
            .where(
                TemplateDispatch.order_id.in_(order_ids),
                TemplateDispatch.status.in_([MessageStatus.SENT, MessageStatus.FAILED, MessageStatus.PENDING]),
            )
            .order_by(TemplateDispatch.sent_at)
        )
        return await self._grouped(stmt)

    async def conversation_by_order(self, order_ids: list[UUID]) -> dict[UUID, RowMapping]:
        """The customer's latest thread on the order's inbox, which other credentials on that inbox may share."""
        stmt = (
            select(
                Order.id.label("order_id"),
                Conversation.id,
                Conversation.status,
                Conversation.last_inbound_at,
                last_customer_message().label("last_customer_message"),
                unanswered_count().label("unanswered_count"),
                shared_with(Order.credential_id).label("shared_with"),
            )
            .join(Customer, Customer.id == Order.customer_id)
            .join(Credential, Credential.id == Order.credential_id)
            .join(Conversation, thread_of(Customer, Credential))
            .where(Order.id.in_(order_ids))
            .ext(distinct_on(Order.id))
            .order_by(Order.id, Conversation.last_message_at.desc().nullslast(), Conversation.id.desc())
        )
        return {row["order_id"]: row for row in (await self._db.execute(stmt)).mappings()}

    async def last_call_by_order(self, order_ids: list[UUID], purpose: CallPurpose) -> dict[UUID, Call]:
        stmt = (
            select(Call)
            .where(Call.order_id.in_(order_ids), Call.purpose == purpose)
            .ext(distinct_on(Call.order_id))
            .order_by(Call.order_id, Call.called_at.desc(), Call.id.desc())
        )
        return {call.order_id: call for call in await self._db.scalars(stmt)}

    async def promise_by_order(self, order_ids: list[UUID]) -> dict[UUID, VoucherPromise]:
        stmt = select(VoucherPromise).where(VoucherPromise.order_id.in_(order_ids))
        return {promise.order_id: promise for promise in await self._db.scalars(stmt)}

    async def confirmation_by_order(self, order_ids: list[UUID]) -> dict[UUID, OrderConfirmation]:
        stmt = select(OrderConfirmation).where(OrderConfirmation.order_id.in_(order_ids))
        return {row.order_id: row for row in await self._db.scalars(stmt)}

    async def find_order(self, order_id: UUID, *, credential_ids: list[UUID]) -> Order | None:
        return await self._db.scalar(select(Order).where(Order.id == order_id, Order.credential_id.in_(credential_ids)))

    async def is_listed(self, call_list_id: UUID, order_id: UUID) -> bool:
        return await self._db.get(CallListOrder, (call_list_id, order_id)) is not None

    async def overlaps_open(self, call_list_id: UUID) -> bool:
        """Whether another open list already holds one of this list's orders."""
        other = CallListOrder.__table__.alias("other")
        stmt = (
            select(CallListOrder.order_id)
            .join(other, other.c.order_id == CallListOrder.order_id)
            .join(CallList, CallList.id == other.c.call_list_id)
            .where(
                CallListOrder.call_list_id == call_list_id,
                other.c.call_list_id != call_list_id,
                CallList.closed_at.is_(None),
            )
            .exists()
        )
        return await self._db.scalar(select(stmt))

    async def list_calls(self, order_id: UUID) -> list[Call]:
        stmt = select(Call).where(Call.order_id == order_id).order_by(Call.called_at.desc(), Call.id.desc())
        return list((await self._db.scalars(stmt)).all())

    async def find_call(self, call_id: int, *, credential_ids: list[UUID]) -> Call | None:
        return await self._db.scalar(
            select(Call)
            .join(Order, Order.id == Call.order_id)
            .where(Call.id == call_id, Order.credential_id.in_(credential_ids))
        )

    async def _grouped(self, stmt: Select) -> dict[UUID, list[RowMapping]]:
        """Rows keyed by their order_id column, in query order."""
        grouped: dict[UUID, list[RowMapping]] = defaultdict(list)
        for row in (await self._db.execute(stmt)).mappings():
            grouped[row["order_id"]].append(row)
        return grouped

    @classmethod
    def _summary_stmt(cls) -> Select:
        order_count = (
            select(func.count())
            .select_from(CallListOrder)
            .where(CallListOrder.call_list_id == CallList.id)
            .scalar_subquery()
        )
        called_count = (
            select(func.count(Call.order_id.distinct()))
            .join(CallListOrder, CallListOrder.order_id == Call.order_id)
            .where(CallListOrder.call_list_id == CallList.id, Call.called_at >= CallList.created_at)
            .scalar_subquery()
        )
        sent_orders = TemplateDispatch.order_id.distinct()
        per_stage = (
            select(
                TemplateDispatch.stage,
                func.count(sent_orders).label("sent"),
                func.count(sent_orders).filter(LinkClick.id.is_not(None)).label("opened"),
                func.count(LinkClick.id).label("clicks"),
            )
            .join(CallListOrder, CallListOrder.order_id == TemplateDispatch.order_id)
            .outerjoin(LinkClick, LinkClick.dispatch_id == TemplateDispatch.id)
            .where(
                CallListOrder.call_list_id == CallList.id,
                TemplateDispatch.status == MessageStatus.SENT,
                TemplateDispatch.stage == TemplateStage.CALL_FOLLOWUP,
            )
            .group_by(TemplateDispatch.stage)
            .correlate(CallList)
            .subquery()
        )
        link_stats = func.coalesce(
            select(func.json_agg(aggregate_order_by(per_stage.table_valued(), per_stage.c.stage))).scalar_subquery(),
            literal_column("'[]'::json"),
            type_=JSON,
        )
        rows = (
            cls.order_rows(CallPurpose.REVIEW)
            .join(CallListOrder, CallListOrder.order_id == Order.id)
            .add_columns(CallListOrder.call_list_id)
            .subquery()
        )
        listed = select(func.count()).select_from(rows).where(rows.c.call_list_id == CallList.id)
        done_count = listed.where(rows.c.state.in_([CallState.DONE, CallState.GAVE_UP])).scalar_subquery()
        needs_response_count = listed.where(rows.c.needs_response).scalar_subquery()
        missed_count = listed.where(rows.c.missed).scalar_subquery()
        return select(
            *CallList.__table__.c,
            order_count.label("order_count"),
            order_count.label("total_count"),
            done_count.label("done_count"),
            needs_response_count.label("needs_response_count"),
            missed_count.label("missed_count"),
            called_count.label("called_count"),
            link_stats.label("link_stats"),
        )

    @staticmethod
    def order_rows(purpose: CallPurpose) -> Select:
        """One row per order with its call state for one purpose, so lists, the queue and their counts share one rule."""
        last_call = (
            select(Call.outcome, Call.called_at, Call.resolved_at)
            .where(Call.order_id == Order.id, Call.purpose == purpose)
            .order_by(Call.called_at.desc(), Call.id.desc())
            .limit(1)
            .lateral("last_call")
        )
        calls = (
            select(func.count().label("n")).where(Call.order_id == Order.id, Call.purpose == purpose).lateral("calls")
        )
        customer, credential = aliased(Customer), aliased(Credential)
        latest = (
            select(Conversation.status, Conversation.last_inbound_at)
            .join(customer, customer.id == Order.customer_id)
            .join(credential, credential.id == Order.credential_id)
            .where(thread_of(customer, credential))
            .order_by(Conversation.last_message_at.desc().nullslast(), Conversation.id.desc())
            .limit(1)
            .lateral("latest")
        )
        state = case(
            (last_call.c.outcome.is_(None), CallState.TO_CALL),
            (and_(last_call.c.outcome.in_(RETRY_OUTCOMES), calls.c.n >= MAX_ATTEMPTS), CallState.GAVE_UP),
            (last_call.c.outcome.in_(RETRY_OUTCOMES), CallState.CALL_BACK),
            (and_(last_call.c.outcome == CallOutcome.UNHAPPY, last_call.c.resolved_at.is_(None)), CallState.UNHAPPY),
            else_=CallState.DONE,
        )
        needs_response = func.coalesce(latest.c.status == ConversationState.NEEDS_RESPONSE, false())
        missed = func.coalesce(latest.c.status == ConversationState.MISSED, false())
        voucher = (
            select(VoucherPromise.id)
            .where(VoucherPromise.order_id == Order.id, VoucherPromise.confirmed_at.is_(None))
            .exists()
        )
        call_followup = (
            select(TemplateDispatch.id)
            .join(LinkClick, LinkClick.dispatch_id == TemplateDispatch.id)
            .where(
                TemplateDispatch.order_id == Order.id,
                TemplateDispatch.stage == TemplateStage.CALL_FOLLOWUP,
                TemplateDispatch.status == MessageStatus.SENT,
            )
            .exists()
        )
        call_back_at = case((state == CallState.CALL_BACK, last_call.c.called_at + timedelta(minutes=COOLDOWN_MINUTES)))
        return (
            select(
                Order.id.label("order_id"),
                calls.c.n.label("call_count"),
                state.label("state"),
                call_back_at.label("call_back_at"),
                last_call.c.called_at.label("last_called_at"),
                needs_response.label(CallListFlag.NEEDS_RESPONSE),
                missed.label(CallListFlag.MISSED),
                case((needs_response, latest.c.last_inbound_at)).label("waiting_since"),
                voucher.label(CallListFlag.VOUCHER),
                call_followup.label(CallListFlag.CALL_FOLLOWUP),
            )
            .select_from(Order)
            .join(calls, true())
            .outerjoin(last_call, true())
            .outerjoin(latest, true())
        )

    @classmethod
    def listed_rows(cls, call_list_id: UUID) -> Subquery:
        return (
            cls.order_rows(CallPurpose.REVIEW)
            .join(CallListOrder, CallListOrder.order_id == Order.id)
            .where(CallListOrder.call_list_id == call_list_id)
            .subquery("rows")
        )

    @classmethod
    def _matches(cls, rows: Subquery, filters: CallListOrderFilter) -> list[ColumnElement[bool]]:
        in_state = [rows.c.state == filters.state] if filters.state is not None else []
        return [*in_state, *(rows.c[flag] for flag in filters.flags), *cls._picked(rows, filters)]

    @classmethod
    def _picked(cls, rows: Subquery, filters: CallListOrderFilter) -> list[ColumnElement[bool]]:
        return [cls.holds(filters.product_ids, rows.c.order_id)] if filters.product_ids else []

    @staticmethod
    def _order_by(rows: Subquery, query: CallListOrderQuery) -> list[ColumnElement]:
        """Desc flips the sort's own keys; cooling rows stay last and order_date, order_id stays the ascending tie."""
        cooling = case((rows.c.call_back_at > func.now(), 1), else_=0)
        fixed, keys = {
            CallListOrderSort.ORDER: ([], [Order.order_date, Order.id]),
            CallListOrderSort.LAST_CALL: ([], [rows.c.last_called_at]),
            CallListOrderSort.WAITING: ([cooling], [rows.c.waiting_since]),
        }[query.sort]
        directed = [(key.desc() if query.desc else key.asc()).nulls_last() for key in keys]
        return [*fixed, *directed, Order.order_date, Order.id]

    @staticmethod
    def _order_stmt(rows: Subquery) -> Select:
        sendable_stages = func.array(
            select(MessageRule.stage)
            .distinct()
            .where(MessageRule.credential_id == Order.credential_id, MessageRule.enabled)
            .order_by(MessageRule.stage)
            .scalar_subquery()
        )
        return (
            select(
                Order.id.label("order_id"),
                Order.external_id.label("order_external_id"),
                Order.order_date,
                Order.status,
                Order.currency,
                Customer.id.label("customer_id"),
                Customer.name.label("customer_name"),
                Customer.phone,
                Customer.whatsapp_phone,
                func.nullif(func.concat_ws(", ", Address.street, Address.city, Address.suburb), "").label(
                    "shipping_address"
                ),
                sendable_stages.label("sendable_stages"),
                rows.c.call_count,
                rows.c.state,
                rows.c.call_back_at,
            )
            .select_from(rows)
            .join(Order, Order.id == rows.c.order_id)
            .join(Customer, Customer.id == Order.customer_id)
            .outerjoin(Address, Address.customer_id == Customer.id)
        )

    @classmethod
    def _product_counts(cls, credential_id: UUID, filters: FilterSelection, tz: str) -> Select:
        """Counted over matched orders before the product filter, so the manager can tick any of them."""
        matched = cls._matched(credential_id, filters, tz).subquery()
        free = cls._matched(credential_id, filters, tz).where(cls._kept(filters), not_(cls._listed()))
        pending = cls._pending(credential_id, filters, tz)
        orders = func.count(OrderProduct.order_id.distinct())
        name = func.coalesce(Product.display_name, Product.name)
        return (
            select(
                Product.id.label("product_id"),
                name.label("name"),
                Product.pnk,
                Product.part_number,
                Product.image_url,
                Product.url,
                orders.label("orders"),
                orders.filter(cls._listed(OrderProduct.order_id)).label("listed"),
                orders.filter(OrderProduct.order_id.in_(pending)).label("taken"),
                orders.filter(OrderProduct.order_id.in_(free)).label("available"),
            )
            .join(OrderProduct, OrderProduct.product_id == Product.id)
            .join(matched, matched.c.id == OrderProduct.order_id)
            .group_by(Product.id)
            .order_by(orders.desc(), name, Product.id)
        )

    @staticmethod
    def _matched(credential_id: UUID, filters: FilterSelection, tz: str) -> Select:
        """Base set for both preview and freeze, so the preview total equals the rows create inserts."""
        return select(Order.id).where(
            Order.credential_id == credential_id,
            *local_days_where(Order.order_date, filters.date_from, filters.date_to, tz),
            Order.status.in_(filters.statuses),
        )

    @classmethod
    def _pending(cls, credential_id: UUID, filters: FilterSelection, tz: str) -> Select:
        """An order stays while one of its lines is uncapped or within its cap, so a shared order lands once."""
        free = cls._matched(credential_id, filters, tz).where(
            cls._kept(filters), not_(cls._listed()), Order.id.not_in(filters.exclude_order_ids)
        )
        if not filters.caps:
            return free
        cap = case(filters.cap_map, value=OrderProduct.product_id)
        rank = func.dense_rank().over(partition_by=OrderProduct.product_id, order_by=(Order.order_date, Order.id))
        ranked = (
            free.with_only_columns(Order.id, cap.label("cap"), rank.label("rank"))
            .join(OrderProduct, OrderProduct.order_id == Order.id)
            .subquery()
        )
        kept = select(ranked.c.id).where(or_(ranked.c.cap.is_(None), ranked.c.rank <= ranked.c.cap))
        return free.where(Order.id.in_(kept))

    @classmethod
    def _selected(cls, credential_id: UUID, selection: Selection, tz: str) -> Select:
        """Picked ids skip the date, status and product rules; the manager chose each one."""
        match selection:
            case IdsSelection(order_ids=order_ids):
                return select(Order.id).where(
                    Order.id.in_(order_ids), Order.credential_id == credential_id, not_(cls._listed())
                )
        return cls._pending(credential_id, selection, tz)

    @classmethod
    def _kept(cls, filters: FilterSelection) -> ColumnElement[bool]:
        match filters.products:
            case OnlyProducts() as only:
                return cls.holds(only.product_ids)
            case ExceptProducts(product_ids=product_ids):
                return not_(cls.holds(product_ids))
        return true()

    @staticmethod
    def holds(product_ids: list[UUID], order_id: ColumnElement[UUID] = Order.id) -> ColumnElement[bool]:
        return (
            select(OrderProduct.id)
            .where(OrderProduct.order_id == order_id, OrderProduct.product_id.in_(product_ids))
            .correlate_except(OrderProduct)
            .exists()
        )

    @staticmethod
    def _listed(order_id: ColumnElement[UUID] = Order.id) -> ColumnElement[bool]:
        """Only open lists count, so orders of a closed list can go into a new one."""
        return (
            select(CallListOrder.order_id)
            .join(CallList, CallList.id == CallListOrder.call_list_id)
            .where(CallListOrder.order_id == order_id, CallList.closed_at.is_(None))
            .correlate_except(CallListOrder, CallList)
            .exists()
        )

    @staticmethod
    def _visible(
        credential_ids: list[UUID], managed_credential_ids: list[UUID], caller_id: UUID
    ) -> ColumnElement[bool]:
        """A caller sees the lists assigned to them, closed included; a manager sees every list of the accounts they manage."""
        return and_(
            CallList.credential_id.in_(credential_ids),
            or_(CallList.credential_id.in_(managed_credential_ids), caller_id == any_(CallList.assigned_user_ids)),
        )
