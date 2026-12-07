from datetime import UTC, datetime

from sqlalchemy import RowMapping, case, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.events.chatwoot import ChatwootWebhookEvent
from src.events.conversations import WindowClosingEvent
from src.events.dispatches import DispatchRetryEvent
from src.events.event_publisher import EventPublisher
from src.models import Conversation, Credential, Customer, TemplateDispatch
from src.services.conversations.repository import ConversationRepository
from src.services.messaging.repository import MessageRepository
from src.services.messaging.schemas import ChatwootMessageIn
from src.services.messaging.states import DISPATCH_STATES


class WebhookRepository:
    def __init__(self, session: AsyncSession, publisher: EventPublisher) -> None:
        self._db = session
        self._publisher = publisher
        self._messages = MessageRepository(session)
        self.conversations = ConversationRepository(session)

    async def upsert_conversation(self, event: ChatwootWebhookEvent, *, advance_last_message: bool) -> int:
        conv = event.conversation
        contact_id = conv.contact_inbox.contact_id if conv.contact_inbox else None
        now = datetime.now(UTC)
        inbound_at = None if event.is_outbound else (event.created_at_dt or now)
        insert_stmt = pg_insert(Conversation).values(
            chatwoot_account_id=event.account_id,
            chatwoot_id=conv.id,
            chatwoot_inbox_id=event.inbox.id if event.inbox else None,
            chatwoot_contact_id=contact_id,
            phone=None if event.is_outbound else event.sender.phone_number,
            additional_attributes=conv.additional_attributes,
            last_inbound_at=inbound_at,
            last_message_at=now,
        )
        update_set = {
            "additional_attributes": insert_stmt.excluded.additional_attributes,
            "updated_at": now,
            "phone": func.coalesce(Conversation.phone, insert_stmt.excluded.phone),
            "last_inbound_at": func.greatest(Conversation.last_inbound_at, insert_stmt.excluded.last_inbound_at),
            "last_message_at": func.greatest(Conversation.last_message_at, now if advance_last_message else None),
        }
        stmt = insert_stmt.on_conflict_do_update(
            index_elements=["chatwoot_account_id", "chatwoot_id"],
            set_=update_set,
        ).returning(Conversation.id)
        result = await self._db.execute(stmt)
        return result.scalar_one()

    async def schedule_window_close(self, *, conversation_id: int, message_id: int) -> None:
        await self._publisher.publish(WindowClosingEvent(conversation_id=conversation_id, message_id=message_id))

    async def link_customer_by_phone(self, *, conversation_id: int, phone: str) -> None:
        result = await self._db.execute(
            select(Customer.id)
            .join(Credential, Credential.id == Customer.credential_id)
            .join(Conversation, Conversation.chatwoot_inbox_id == Credential.chatwoot_inbox_id)
            .where(Conversation.id == conversation_id, or_(Customer.phone == phone, Customer.whatsapp_phone == phone))
            .limit(2)
        )
        matches = result.scalars().all()
        if len(matches) != 1:
            return
        await self._db.execute(
            update(Conversation)
            .where(
                Conversation.id == conversation_id,
                Conversation.customer_id.is_(None),
            )
            .values(customer_id=matches[0])
        )

    async def insert_message_if_new(self, event: ChatwootWebhookEvent, conversation_id: int) -> int | None:
        return await self._messages.insert_if_new(
            ChatwootMessageIn.model_validate(event.model_dump()), conversation_id=conversation_id
        )

    async def upsert_message(self, event: ChatwootWebhookEvent, conversation_id: int) -> int:
        return await self._messages.upsert_delivery(
            ChatwootMessageIn.model_validate(event.model_dump()), conversation_id=conversation_id
        )

    async def mark_dispatch_delivery(self, event: ChatwootWebhookEvent) -> RowMapping | None:
        """Flips the dispatch between sent and failed as Meta's verdicts arrive for the message it produced."""
        status = event.delivery_status
        if status is None:
            return None
        transitions = {
            current.value: following.value
            for current, state in DISPATCH_STATES.items()
            if (following := state.after_verdict(status)) is not None
        }
        result = await self._db.execute(
            update(TemplateDispatch)
            .where(TemplateDispatch.chatwoot_message_id == event.id, TemplateDispatch.status.in_(transitions))
            .values(status=case(transitions, value=TemplateDispatch.status), last_error=event.external_error)
            .returning(TemplateDispatch.id, TemplateDispatch.attempts)
        )
        return result.mappings().one_or_none()

    async def schedule_retry(self, *, dispatch_id: int, attempt: int) -> None:
        await self._publisher.publish(DispatchRetryEvent(dispatch_id=dispatch_id, attempt=attempt))
