from uuid import UUID

from sqlalchemy import Date, Numeric, Select, String, Uuid, cast, func, literal_column, null, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.engine import RowMapping
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.sql.selectable import Subquery

from src.core.enums import (
    CallMetric,
    CallNoteSort,
    CallOutcome,
    CallPurpose,
    MessageDirection,
    MessageStatus,
    ReviewIntent,
    SearchRefKind,
    StatisticsGroupBy,
    TemplateStage,
)
from src.core.search import Search, SearchPage
from src.core.table import TablePage
from src.core.timezones import wall_clock_sql
from src.models import (
    Call,
    CallList,
    Conversation,
    LinkClick,
    Message,
    Order,
    OrderProduct,
    Product,
    Review,
    ReviewCredential,
    ReviewOrder,
    TemplateDispatch,
)
from src.services.conversations.queries import visible_to
from src.services.statistics.schemas import (
    CallNoteOut,
    CallNoteQuery,
    CallSummaryOut,
    CallTableQuery,
    CallTableRowOut,
    DispatchFunnelRowOut,
    Granularity,
    MessageVolumePointOut,
    OverviewOut,
    ReportPeriod,
    ResponseRatePointOut,
    StatisticsSearchItem,
    TemplateResponseRateOut,
)
from src.services.statistics.utils import period_bucket, period_series

PICKS = {
    SearchRefKind.PRODUCT: OrderProduct.product_id.in_,
    SearchRefKind.CALL_LIST: Call.call_list_id.in_,
    SearchRefKind.AGENT: Call.agent_user_id.in_,
}


def _by_product(rows: Subquery) -> Select:
    return (
        select(
            (literal_column(f"'{SearchRefKind.PRODUCT}:'", String) + cast(Product.id, String)).label("ref"),
            func.coalesce(Product.display_name, Product.name).label("name"),
            Product.pnk.label("secondary"),
            Product.part_number.label("part_number"),
            Product.name.label("full_name"),
            Product.image_url.label("image_url"),
            Product.credential_id.label("credential_id"),
        )
        .select_from(rows)
        .join(Product, Product.id == rows.c.product_id)
    )


def _by_agent(rows: Subquery) -> Select:
    """The agent's name lives in SellUp, so the row carries the user id alone."""
    return select(
        (literal_column(f"'{SearchRefKind.AGENT}:'", String) + cast(rows.c.agent_user_id, String)).label("ref"),
        cast(null(), String).label("name"),
        cast(null(), String).label("secondary"),
        cast(null(), String).label("part_number"),
        cast(null(), String).label("full_name"),
        cast(null(), String).label("image_url"),
        cast(null(), Uuid).label("credential_id"),
    ).select_from(rows)


def _by_call_list(rows: Subquery) -> Select:
    return (
        select(
            (literal_column(f"'{SearchRefKind.CALL_LIST}:'", String) + cast(CallList.id, String)).label("ref"),
            CallList.name.label("name"),
            cast(null(), String).label("secondary"),
            cast(null(), String).label("part_number"),
            cast(null(), String).label("full_name"),
            cast(null(), String).label("image_url"),
            CallList.credential_id.label("credential_id"),
        )
        .select_from(rows)
        .outerjoin(CallList, CallList.id == rows.c.call_list_id)
    )


GROUPS = {
    StatisticsGroupBy.PRODUCT: _by_product,
    StatisticsGroupBy.AGENT: _by_agent,
    StatisticsGroupBy.CALL_LIST: _by_call_list,
}


class StatisticsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._db = session

    async def overview(self, *, credential_ids: list[UUID], period: ReportPeriod) -> OverviewOut:
        sent_at = func.timezone("UTC", TemplateDispatch.sent_at)
        first_reply = self._first_reply_at(sent_at)
        ttr = func.extract("epoch", first_reply - sent_at)
        is_sent = TemplateDispatch.status == MessageStatus.SENT
        stmt = (
            select(
                func.count().filter(is_sent).label("sent"),
                func.count().filter(TemplateDispatch.status == MessageStatus.SKIPPED).label("skipped"),
                func.count().filter(TemplateDispatch.status == MessageStatus.PENDING).label("pending"),
                func.count().filter(is_sent, first_reply.is_not(None)).label("responded"),
                (func.percentile_cont(0.5).within_group(ttr).filter(is_sent) / 60.0).label("median_response_minutes"),
                (func.avg(ttr).filter(is_sent) / 60.0).label("avg_response_minutes"),
            )
            .select_from(TemplateDispatch)
            .join(Order, TemplateDispatch.order_id == Order.id)
            .where(Order.credential_id.in_(credential_ids), sent_at >= period.start, sent_at < period.end)
        )
        return OverviewOut(**(await self._db.execute(stmt)).one()._mapping)

    async def template_response_rates(
        self, *, credential_ids: list[UUID], period: ReportPeriod
    ) -> list[TemplateResponseRateOut]:
        sent_at = func.timezone("UTC", TemplateDispatch.sent_at)
        first_reply = self._first_reply_at(sent_at)
        ttr = func.extract("epoch", first_reply - sent_at)
        stmt = (
            select(
                TemplateDispatch.template_name,
                TemplateDispatch.stage,
                func.count().label("sent"),
                func.count().filter(first_reply.is_not(None)).label("responded"),
                (func.percentile_cont(0.5).within_group(ttr) / 60.0).label("median_response_minutes"),
            )
            .select_from(TemplateDispatch)
            .join(Order, TemplateDispatch.order_id == Order.id)
            .where(
                Order.credential_id.in_(credential_ids),
                TemplateDispatch.status == MessageStatus.SENT,
                sent_at >= period.start,
                sent_at < period.end,
            )
            .group_by(TemplateDispatch.template_name, TemplateDispatch.stage)
        )
        rows = (await self._db.execute(stmt)).all()
        out = [TemplateResponseRateOut(**row._mapping) for row in rows]
        out.sort(key=lambda r: r.response_rate, reverse=True)
        return out

    async def response_rate_series(
        self, *, credential_ids: list[UUID], period: ReportPeriod, granularity: Granularity
    ) -> list[ResponseRatePointOut]:
        sent_at = func.timezone("UTC", TemplateDispatch.sent_at)
        first_reply = self._first_reply_at(sent_at)
        bucket = period_bucket(wall_clock_sql(TemplateDispatch.sent_at, period.tz), granularity)
        data = (
            select(
                bucket.label("bucket"),
                func.count().label("sent"),
                func.count().filter(first_reply.is_not(None)).label("responded"),
            )
            .select_from(TemplateDispatch)
            .join(Order, TemplateDispatch.order_id == Order.id)
            .where(
                Order.credential_id.in_(credential_ids),
                TemplateDispatch.status == MessageStatus.SENT,
                sent_at >= period.start,
                sent_at < period.end,
            )
            .group_by(bucket)
            .subquery()
        )
        periods = period_series(period.start, period.end, granularity)
        stmt = (
            select(
                cast(periods.c.period_start, Date).label("period"),
                func.coalesce(data.c.sent, 0).label("sent"),
                func.coalesce(data.c.responded, 0).label("responded"),
            )
            .select_from(periods.outerjoin(data, data.c.bucket == periods.c.period_start))
            .order_by(periods.c.period_start)
        )
        rows = (await self._db.execute(stmt)).all()
        return [ResponseRatePointOut(**row._mapping) for row in rows]

    async def dispatch_funnel(self, *, credential_ids: list[UUID], period: ReportPeriod) -> list[DispatchFunnelRowOut]:
        sent_at = func.timezone("UTC", TemplateDispatch.sent_at)
        stmt = (
            select(TemplateDispatch.stage, TemplateDispatch.status, func.count().label("count"))
            .select_from(TemplateDispatch)
            .join(Order, TemplateDispatch.order_id == Order.id)
            .where(Order.credential_id.in_(credential_ids), sent_at >= period.start, sent_at < period.end)
            .group_by(TemplateDispatch.stage, TemplateDispatch.status)
            .order_by(TemplateDispatch.stage, TemplateDispatch.status)
        )
        rows = (await self._db.execute(stmt)).all()
        return [DispatchFunnelRowOut(**row._mapping) for row in rows]

    async def message_volume_series(
        self, *, credential_ids: list[UUID], period: ReportPeriod, granularity: Granularity
    ) -> list[MessageVolumePointOut]:
        bucket = period_bucket(wall_clock_sql(Message.chatwoot_created_at, period.tz), granularity)
        data = (
            select(
                bucket.label("bucket"),
                func.count().filter(Message.direction == MessageDirection.INCOMING).label("incoming"),
                func.count().filter(Message.direction == MessageDirection.OUTGOING).label("outgoing"),
                func.count().filter(Message.direction == MessageDirection.TEMPLATE).label("template"),
            )
            .select_from(Message)
            .join(Conversation, Message.conversation_id == Conversation.id)
            .where(
                visible_to(credential_ids),
                Message.is_private.is_(False),
                Message.chatwoot_created_at >= period.start,
                Message.chatwoot_created_at < period.end,
            )
            .group_by(bucket)
            .subquery()
        )
        periods = period_series(period.start, period.end, granularity)
        stmt = (
            select(
                cast(periods.c.period_start, Date).label("period"),
                func.coalesce(data.c.incoming, 0).label("incoming"),
                func.coalesce(data.c.outgoing, 0).label("outgoing"),
                func.coalesce(data.c.template, 0).label("template"),
            )
            .select_from(periods.outerjoin(data, data.c.bucket == periods.c.period_start))
            .order_by(periods.c.period_start)
        )
        rows = (await self._db.execute(stmt)).all()
        return [MessageVolumePointOut(**row._mapping) for row in rows]

    async def call_summary(
        self, *, credential_ids: list[UUID], period: ReportPeriod, picked: dict[SearchRefKind, list[int | UUID]]
    ) -> RowMapping:
        rows = self._called_orders(credential_ids, period, picked)
        synced_until = (
            select(func.max(Review.reviewed_at))
            .join(ReviewCredential, ReviewCredential.review_id == Review.id)
            .where(ReviewCredential.credential_id.in_(credential_ids))
            .scalar_subquery()
        )
        stmt = select(
            *(expr.label(key) for key, expr in self._metrics(rows).items() if key in CallSummaryOut.model_fields),
            synced_until.label("reviews_synced_until"),
        )
        return (await self._db.execute(stmt)).mappings().one()

    async def call_table(
        self, *, credential_ids: list[UUID], period: ReportPeriod, query: CallTableQuery
    ) -> TablePage[CallTableRowOut]:
        rows = self._called_orders(credential_ids, period, query.picked)
        metrics = self._metrics(rows)
        groups = GROUPS[query.group_by](rows)
        stmt = (
            groups.add_columns(
                *(expr.label(key) for key, expr in metrics.items() if key in CallTableRowOut.model_fields)
            )
            .group_by(*groups.selected_columns)
            .having(*query.having(metrics))
        )
        return await query.paged(self._db, stmt, metrics, CallTableRowOut, groups.selected_columns.ref)

    async def call_notes(
        self, *, credential_ids: list[UUID], period: ReportPeriod, query: CallNoteQuery
    ) -> TablePage[CallNoteOut]:
        """The note of each order's last review call, so the list matches the outcome counts beside it."""
        rows = self._called_orders(credential_ids, period, query.picked)
        outcomes = [rows.c.outcome.in_(query.outcomes)] if query.outcomes else []
        notes = (
            select(
                rows.c.call_id,
                rows.c.order_id,
                rows.c.call_list_id,
                rows.c.outcome,
                rows.c.note,
                rows.c.agent_user_id,
                rows.c.called_at,
                rows.c.resolved_at,
            )
            .where(func.btrim(rows.c.note) != "", *outcomes)
            .distinct()
            .subquery("notes")
        )
        return await query.paged(
            self._db, select(notes), {CallNoteSort.CALLED_AT: notes.c.called_at}, CallNoteOut, notes.c.call_id.desc()
        )

    async def search_calls(self, *, credential_ids: list[UUID], search: Search) -> SearchPage[StatisticsSearchItem]:
        """Products before lists; a product shows only when an order holding it got a review call."""
        called = (
            select(Call.id)
            .join(OrderProduct, OrderProduct.order_id == Call.order_id)
            .where(
                OrderProduct.product_id == Product.id,
                OrderProduct.sale_price_without_vat_per_unit > 0,
                Call.purpose == CallPurpose.REVIEW,
            )
            .correlate_except(Call, OrderProduct)
            .exists()
        )
        lists = select(CallList.id, CallList.name, CallList.credential_id, CallList.closed_at).where(
            CallList.credential_id.in_(credential_ids)
        )
        lists = search.where(lists, CallList.name)
        return await search.mixed(
            self._db,
            SearchPage[StatisticsSearchItem],
            search.products(Product.credential_id.in_(credential_ids), called),
            search.ranked(
                lists,
                SearchRefKind.CALL_LIST,
                CallList.closed_at.is_not(None),
                CallList.created_at.desc(),
                CallList.id.desc(),
            ),
        )

    @staticmethod
    def _called_orders(
        credential_ids: list[UUID], period: ReportPeriod, picked: dict[SearchRefKind, list[int | UUID]]
    ) -> Subquery:
        """One row per paid line of a called order, so a gift never inherits its main product's taps and reviews."""
        picks = [PICKS[kind](ids) for kind, ids in picked.items() if ids]
        called = (
            select(
                Call.id.label("call_id"),
                Call.order_id,
                Call.agent_user_id,
                Call.call_list_id,
                Call.outcome,
                Call.review_intent,
                Call.note,
                Call.called_at,
                Call.resolved_at,
                func.min(Call.called_at).over(partition_by=Call.order_id).label("first_called"),
                OrderProduct.product_id,
                Product.pnk,
            )
            .join(Order, Order.id == Call.order_id)
            .join(OrderProduct, OrderProduct.order_id == Call.order_id)
            .join(Product, Product.id == OrderProduct.product_id)
            .where(
                Order.credential_id.in_(credential_ids),
                Call.purpose == CallPurpose.REVIEW,
                Call.called_at >= period.start,
                Call.called_at < period.end,
                OrderProduct.sale_price_without_vat_per_unit > 0,
                *picks,
            )
            .ext(distinct_on(Call.order_id, OrderProduct.product_id))
            .order_by(Call.order_id, OrderProduct.product_id, Call.called_at.desc(), Call.id.desc())
            .subquery("called")
        )
        tapped = (
            select(LinkClick.id)
            .join(TemplateDispatch, TemplateDispatch.id == LinkClick.dispatch_id)
            .where(
                TemplateDispatch.order_id == called.c.order_id,
                TemplateDispatch.product_id == called.c.product_id,
                TemplateDispatch.stage == TemplateStage.CALL_FOLLOWUP,
            )
            .exists()
        )
        worst_rating = (
            select(func.min(Review.rating))
            .join(ReviewOrder, ReviewOrder.review_id == Review.id)
            .where(
                ReviewOrder.order_id == called.c.order_id,
                Review.pnk == called.c.pnk,
                Review.removed_at.is_(None),
                Review.reviewed_at > called.c.first_called,
            )
            .scalar_subquery()
        )
        return select(called, tapped.label("tapped"), worst_rating.label("worst_rating")).subquery("scored")

    @staticmethod
    def _metrics(rows: Subquery) -> dict[CallMetric, ColumnElement]:
        """Orders are counted distinct, since grouping by product repeats an order once per line."""

        def orders(*where: ColumnElement[bool]) -> ColumnElement:
            return func.count(rows.c.order_id.distinct()).filter(*where)

        def rate(part: ColumnElement, whole: ColumnElement) -> ColumnElement:
            return func.coalesce(func.round(cast(100 * part, Numeric) / func.nullif(whole, 0), 1), 0)

        called = orders()
        reached = orders(rows.c.outcome != CallOutcome.UNREACHABLE)
        satisfied = orders(rows.c.outcome == CallOutcome.SATISFIED)
        will_review = orders(rows.c.review_intent == ReviewIntent.WILL_REVIEW)
        taps = orders(rows.c.tapped)
        reviews = orders(rows.c.worst_rating.is_not(None))
        return {
            CallMetric.CALLED: called,
            CallMetric.REACHED: reached,
            CallMetric.SATISFIED: satisfied,
            CallMetric.SATISFIED_RATE: rate(satisfied, reached),
            CallMetric.WILL_REVIEW: will_review,
            CallMetric.TAPS: taps,
            CallMetric.REVIEWS: reviews,
            CallMetric.CALLED_REVIEW_RATE: rate(reviews, called),
            CallMetric.TAPPED_REVIEW_RATE: rate(orders(rows.c.tapped, rows.c.worst_rating.is_not(None)), taps),
            CallMetric.LOW_RATINGS: orders(rows.c.worst_rating <= 2),
            CallMetric.GIFT: orders(rows.c.outcome == CallOutcome.GIFT),
            CallMetric.NOT_USED_YET: orders(rows.c.outcome == CallOutcome.NOT_USED_YET),
            CallMetric.OTHER: orders(rows.c.outcome == CallOutcome.OTHER),
            CallMetric.UNHAPPY: orders(rows.c.outcome == CallOutcome.UNHAPPY),
        }

    @staticmethod
    def _first_reply_at(sent_at):
        """A reply belongs to the latest template before it, since one thread carries every order's sends."""
        sent, later = aliased(Message), aliased(Message)
        next_send_at = (
            select(func.min(later.chatwoot_created_at))
            .where(
                later.conversation_id == sent.conversation_id,
                later.direction == MessageDirection.TEMPLATE,
                later.chatwoot_created_at > sent.chatwoot_created_at,
            )
            .scalar_subquery()
        )
        return (
            select(func.min(Message.chatwoot_created_at))
            .select_from(sent)
            .join(Message, Message.conversation_id == sent.conversation_id)
            .where(
                sent.chatwoot_id == TemplateDispatch.chatwoot_message_id,
                Message.direction == MessageDirection.INCOMING,
                Message.chatwoot_created_at > sent_at,
                Message.chatwoot_created_at < func.coalesce(next_send_at, literal_column("'infinity'::timestamptz")),
            )
            .correlate(TemplateDispatch)
            .scalar_subquery()
        )
