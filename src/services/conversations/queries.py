from uuid import UUID

from sqlalchemy import ARRAY, ColumnElement, String, and_, func, literal, literal_column, not_, select
from sqlalchemy.orm import aliased

from src.core.enums import MessageDirection
from src.models import Conversation, Credential, Customer, Message

SELLER_DIRECTIONS = [MessageDirection.OUTGOING, MessageDirection.TEMPLATE]


def thread_of(customer: type[Customer], credential: type[Credential]) -> ColumnElement[bool]:
    """One phone on one inbox is one thread; the phone is the number we send to, an equality the planner can hash."""
    return and_(
        Conversation.chatwoot_inbox_id == credential.chatwoot_inbox_id,
        Conversation.phone == func.coalesce(customer.whatsapp_phone, customer.phone),
    )


def visible_to(credential_ids: list[UUID]) -> ColumnElement[bool]:
    customer, credential = aliased(Customer), aliased(Credential)
    return (
        select(customer.id)
        .join(credential, credential.id == customer.credential_id)
        .where(thread_of(customer, credential), customer.credential_id.in_(credential_ids))
        .correlate_except(customer, credential)
        .exists()
    )


def shared_with(credential_id: ColumnElement[UUID]) -> ColumnElement[list[str]]:
    """The other credentials on the thread's inbox that sold to its phone."""
    customer, credential = aliased(Customer), aliased(Credential)
    names = (
        select(func.array_agg(credential.name.distinct()))
        .select_from(credential)
        .join(customer, customer.credential_id == credential.id)
        .where(thread_of(customer, credential), credential.id != credential_id)
        .correlate_except(customer, credential)
        .scalar_subquery()
    )
    return func.coalesce(names, literal([], ARRAY(String)))


def _public_from_customer() -> ColumnElement[bool]:
    return and_(
        Message.conversation_id == Conversation.id,
        Message.is_private.is_(False),
        not_(Message.direction.in_(SELLER_DIRECTIONS)),
    )


def last_customer_message() -> ColumnElement[str | None]:
    """Content of the customer's latest public message, correlated on Conversation."""
    return (
        select(Message.content)
        .where(_public_from_customer())
        .order_by(Message.chatwoot_created_at.desc().nullslast(), Message.id.desc())
        .limit(1)
        .scalar_subquery()
    )


def unanswered_count() -> ColumnElement[int]:
    """Public customer messages newer than the seller's last human reply; a template answers nothing."""
    reply = aliased(Message)
    last_seller_at = (
        select(func.max(reply.chatwoot_created_at))
        .where(
            reply.conversation_id == Conversation.id,
            reply.is_private.is_(False),
            reply.direction == MessageDirection.OUTGOING,
        )
        .correlate(Conversation)
        .scalar_subquery()
    )
    never = literal_column("'-infinity'::timestamptz")
    return (
        select(func.count())
        .select_from(Message)
        .where(_public_from_customer(), Message.chatwoot_created_at > func.coalesce(last_seller_at, never))
        .scalar_subquery()
    )
