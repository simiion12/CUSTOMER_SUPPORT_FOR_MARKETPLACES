from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    Lateral,
    RowMapping,
    and_,
    case,
    func,
    not_,
    select,
    true,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, selectinload

from src.core.enums import ConversationOrder, ConversationState, MessageStatus, SearchRefKind
from src.core.search import Search, SearchPage
from src.models import (
    SERVICE_WINDOW,
    Conversation,
    Credential,
    Customer,
    Message,
    MessageTemplate,
    Order,
    OrderProduct,
    Product,
    TemplateDispatch,
)
from src.services.conversations.queries import shared_with, thread_of, unanswered_count, visible_to
from src.services.conversations.schemas import ConversationSearchItem


class ConversationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._db = session

    async def list_for_credential(
        self,
        *,
        credential_ids: list[UUID],
        status: ConversationState | None,
        open: bool | None,
        failed: bool | None,
        conversation_ids: list[int] | None,
        order_ids: list[UUID] | None,
        product_ids: list[UUID] | None,
        limit: int,
        offset: int,
        order_by: ConversationOrder | None = None,
    ) -> list[Conversation]:
        viewer_id = self._viewer(credential_ids)
        viewer = aliased(Customer)
        stmt = (
            select(
                Conversation,
                viewer,
                Order.external_id,
                unanswered_count().label("unanswered_count"),
                shared_with(viewer.credential_id).label("shared_with"),
            )
            .select_from(Conversation)
            .join(viewer_id, true())
            .join(viewer, viewer.id == viewer_id.c.id)
            .outerjoin(Order, and_(Order.id == Conversation.order_id, Order.credential_id.in_(credential_ids)))
        )
        if status is not None:
            stmt = stmt.where(Conversation.status == status)
        if conversation_ids:
            stmt = stmt.where(Conversation.id.in_(conversation_ids))
        if order_ids or product_ids:
            stmt = stmt.where(self._thread_of_orders(credential_ids, order_ids, product_ids))
        if open is not None:
            is_open = self._window_is_open()
            stmt = stmt.where(is_open if open else not_(is_open))
        if failed:
            stmt = stmt.where(self._has_failed_send())

        stmt = stmt.order_by(*self._ordering(order_by, status)).limit(limit).offset(offset)
        conversations = []
        for conversation, customer, order_external_id, unanswered, shared in (await self._db.execute(stmt)).all():
            conversation.viewer = customer
            conversation.order_external_id = order_external_id
            conversation.unanswered_count = unanswered
            conversation.shared_with = shared
            conversations.append(conversation)
        await self._attach_last_messages(conversations)
        return conversations

    @staticmethod
    def _viewer(credential_ids: list[UUID]) -> Lateral:
        """The viewer's own customer on the thread, so a shared thread shows each credential its customer."""
        customer, credential = aliased(Customer), aliased(Credential)
        return (
            select(customer.id)
            .join(credential, credential.id == customer.credential_id)
            .where(thread_of(customer, credential), customer.credential_id.in_(credential_ids))
            .order_by(customer.id.desc())
            .limit(1)
            .correlate_except(customer, credential)
            .lateral("viewer_id")
        )

    @staticmethod
    def _thread_of_orders(
        credential_ids: list[UUID], order_ids: list[UUID] | None, product_ids: list[UUID] | None
    ) -> ColumnElement[bool]:
        """Order and product picks match the same order, as SellUp's orders filter ANDs them on one line."""
        customer, credential = aliased(Customer), aliased(Credential)
        stmt = (
            select(Order.id)
            .join(customer, customer.id == Order.customer_id)
            .join(credential, credential.id == customer.credential_id)
            .where(thread_of(customer, credential), Order.credential_id.in_(credential_ids))
        )
        if order_ids:
            stmt = stmt.where(Order.id.in_(order_ids))
        if product_ids:
            stmt = stmt.join(OrderProduct, OrderProduct.order_id == Order.id).where(
                OrderProduct.product_id.in_(product_ids)
            )
        return stmt.correlate_except(Order, customer, credential, OrderProduct).exists()

    async def find_order_ids(self, *, credential_ids: list[UUID], external_ids: list[str]) -> list[UUID]:
        """A marketplace number can repeat across credentials, so it resolves to every matching order."""
        stmt = select(Order.id).where(Order.external_id.in_(external_ids), Order.credential_id.in_(credential_ids))
        return list(await self._db.scalars(stmt))

    @staticmethod
    def _ordering(order_by: ConversationOrder | None, status: ConversationState | None) -> list[ColumnElement]:
        """None keeps the legacy order: oldest customer message first under status=needs_response, else newest."""
        newest = Conversation.last_message_at.desc().nullslast()
        match order_by:
            case ConversationOrder.WAITING:
                owed = Conversation.status == ConversationState.NEEDS_RESPONSE
                return [
                    case((owed, 0), else_=1),
                    case((owed, Conversation.last_inbound_at)).asc().nullslast(),
                    newest,
                    Conversation.id.desc(),
                ]
            case ConversationOrder.NEWEST:
                return [newest, Conversation.id.desc()]
            case ConversationOrder.OLDEST:
                return [Conversation.last_message_at.asc().nullslast(), Conversation.id.asc()]
        if status == ConversationState.NEEDS_RESPONSE:
            return [Conversation.last_inbound_at.asc(), Conversation.id.asc()]
        return [newest, Conversation.id.desc()]

    async def counts_for_credential(self, *, credential_ids: list[UUID]) -> dict[str, int]:
        """The queue tabs and the undelivered templates, counted in one pass with the list's own predicates."""
        stmt = (
            select(
                func.count().filter(Conversation.status == ConversationState.NEEDS_RESPONSE).label("needs_response"),
                func.count()
                .filter(Conversation.status == ConversationState.AWAITING_CUSTOMER, self._window_is_open())
                .label("awaiting_customer"),
                func.count().filter(Conversation.status == ConversationState.SNOOZED).label("snoozed"),
                func.count().filter(self._has_failed_send()).label("undelivered"),
            )
            .select_from(Conversation)
            .where(visible_to(credential_ids))
        )
        return dict((await self._db.execute(stmt)).mappings().one())

    async def search_for_credential(
        self, *, credential_ids: list[UUID], search: Search
    ) -> SearchPage[ConversationSearchItem]:
        """Conversations before products; a product shows only when one of its orders has a thread."""
        viewer_id = self._viewer(credential_ids)
        viewer = aliased(Customer)
        conversations = (
            select(
                Conversation.id,
                viewer.name.label("customer_name"),
                Order.external_id.label("order_external_id"),
                Conversation.status,
                Conversation.last_message_at,
            )
            .select_from(Conversation)
            .join(viewer_id, true())
            .join(viewer, viewer.id == viewer_id.c.id)
            .outerjoin(Order, and_(Order.id == Conversation.order_id, Order.credential_id.in_(credential_ids)))
        )
        external_id_prefix = [Order.external_id.like(f"{search.q}%")] if search.q.isdecimal() else []
        conversations = search.where(conversations, viewer.name, extra=external_id_prefix)
        return await search.mixed(
            self._db,
            SearchPage[ConversationSearchItem],
            search.ranked(
                conversations,
                SearchRefKind.CONVERSATION,
                Conversation.last_message_at.desc().nullslast(),
                Conversation.id.desc(),
            ),
            search.products(Product.credential_id.in_(credential_ids), self._has_thread(credential_ids)),
        )

    @staticmethod
    def _has_thread(credential_ids: list[UUID]) -> ColumnElement[bool]:
        customer, credential = aliased(Customer), aliased(Credential)
        return (
            select(OrderProduct.id)
            .join(Order, Order.id == OrderProduct.order_id)
            .join(customer, customer.id == Order.customer_id)
            .join(credential, credential.id == customer.credential_id)
            .join(Conversation, thread_of(customer, credential))
            .where(OrderProduct.product_id == Product.id, Order.credential_id.in_(credential_ids))
            .correlate(Product)
            .exists()
        )

    async def mark_needs_response(self, conversation_id: int) -> None:
        """A customer inbound always wins — reopens resolved/snoozed and owes a reply."""
        await self._db.execute(
            update(Conversation)
            .where(Conversation.id == conversation_id)
            .values(status=ConversationState.NEEDS_RESPONSE)
        )

    async def mark_awaiting_customer(self, conversation_id: int) -> None:
        """Sticky: our reply only clears an owed conversation — resolved/snoozed survive until a customer reopens them."""
        await self._db.execute(
            update(Conversation)
            .where(
                Conversation.id == conversation_id,
                Conversation.status.in_([ConversationState.NEEDS_RESPONSE, ConversationState.MISSED]),
            )
            .values(status=ConversationState.AWAITING_CUSTOMER)
        )

    async def mark_missed(self) -> None:
        """Every owed conversation whose window closed, so the deferred event and the daily sweep share one statement."""
        await self._db.execute(
            update(Conversation)
            .where(
                Conversation.status == ConversationState.NEEDS_RESPONSE,
                Conversation.last_inbound_at < datetime.now(UTC) - SERVICE_WINDOW,
            )
            .values(status=ConversationState.MISSED)
        )

    async def set_status(self, conversation_id: int, status: ConversationState) -> None:
        await self._db.execute(update(Conversation).where(Conversation.id == conversation_id).values(status=status))

    @staticmethod
    def _has_failed_send() -> ColumnElement[bool]:
        return (
            select(TemplateDispatch.id)
            .where(TemplateDispatch.conversation_id == Conversation.id, TemplateDispatch.status == MessageStatus.FAILED)
            .exists()
        )

    @staticmethod
    def _window_is_open() -> ColumnElement[bool]:
        """SQL twin of ConversationOut.is_open — the 24h WhatsApp window."""
        cutoff = datetime.now(UTC) - SERVICE_WINDOW
        return and_(
            Conversation.last_inbound_at.is_not(None),
            Conversation.last_inbound_at >= cutoff,
        )

    async def _attach_last_messages(self, conversations: list[Conversation]) -> None:
        # One batched DISTINCT ON instead of N+1 — the conversation list only needs
        # a preview, and the full thread is lazy-loaded via the messages endpoint.
        # Excludes private notes so the preview matches what the customer saw.
        if not conversations:
            return
        latest = (
            select(Message)
            .ext(distinct_on(Message.conversation_id))
            .where(
                Message.conversation_id.in_([c.id for c in conversations]),
                Message.is_private.is_(False),
            )
            .order_by(
                Message.conversation_id,
                Message.chatwoot_created_at.desc().nullslast(),
                Message.id.desc(),
            )
        )
        rows = (await self._db.execute(latest)).scalars().all()
        by_conv = {m.conversation_id: m for m in rows}
        for conv in conversations:
            conv.last_message = by_conv.get(conv.id)

    async def find_for_credential(self, *, credential_ids: list[UUID], conversation_id: int) -> Conversation | None:
        stmt = select(Conversation).where(Conversation.id == conversation_id, visible_to(credential_ids))
        result = await self._db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_message_with_attachments(self, message_id: int) -> Message:
        stmt = select(Message).where(Message.id == message_id).options(selectinload(Message.attachments))
        return (await self._db.execute(stmt)).scalar_one()

    async def list_messages(self, *, conversation_id: int, limit: int, before_id: int | None) -> Sequence[RowMapping]:
        """Latest page before the cursor message, oldest first; a cursor, not offset, so new inbounds never shift it."""
        stmt = (
            select(
                Message,
                TemplateDispatch.id.label("dispatch_id"),
                TemplateDispatch.status.label("dispatch_status"),
                TemplateDispatch.button_url,
                TemplateDispatch.header_url,
                MessageTemplate.button_text,
            )
            .outerjoin(TemplateDispatch, TemplateDispatch.chatwoot_message_id == Message.chatwoot_id)
            .outerjoin(Order, Order.id == TemplateDispatch.order_id)
            .outerjoin(
                MessageTemplate,
                and_(
                    MessageTemplate.credential_id == Order.credential_id,
                    MessageTemplate.name == TemplateDispatch.template_name,
                ),
            )
            .where(Message.conversation_id == conversation_id)
            .options(selectinload(Message.attachments))
            .order_by(Message.chatwoot_created_at.desc(), Message.id.desc())
            .limit(limit)
        )
        if before_id is not None:
            cursor = aliased(Message)
            cursor_at = select(cursor.chatwoot_created_at).where(cursor.id == before_id).scalar_subquery()
            stmt = stmt.where(tuple_(Message.chatwoot_created_at, Message.id) < tuple_(cursor_at, before_id))
        rows = (await self._db.execute(stmt)).mappings().all()
        return rows[::-1]
