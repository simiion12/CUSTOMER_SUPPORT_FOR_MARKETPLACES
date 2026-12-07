from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.enums import MessageStatus
from src.models import Conversation, Message, MessageAttachment, Order, TemplateDispatch
from src.services.messaging.schemas import ChatwootAttachmentIn, ChatwootMessageIn


class MessageRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._db = session

    async def find_order(self, order_id: UUID, *, credential_ids: list[UUID]) -> Order | None:
        return await self._db.scalar(select(Order).where(Order.id == order_id, Order.credential_id.in_(credential_ids)))

    async def find_dispatch(self, dispatch_id: int, *, credential_ids: list[UUID]) -> TemplateDispatch | None:
        stmt = (
            select(TemplateDispatch)
            .join(Order, Order.id == TemplateDispatch.order_id)
            .where(TemplateDispatch.id == dispatch_id, Order.credential_id.in_(credential_ids))
        )
        return await self._db.scalar(stmt)

    async def sent_at_by_stage(self, order_id: UUID) -> dict[str, datetime]:
        """A FAILED dispatch is resendable, so it does not count as sent."""
        stmt = select(TemplateDispatch.stage, TemplateDispatch.sent_at).where(
            TemplateDispatch.order_id == order_id, TemplateDispatch.status != MessageStatus.FAILED
        )
        return {row.stage: row.sent_at for row in await self._db.execute(stmt)}

    async def find_conversation_id(self, account_id: int, chatwoot_id: int) -> int | None:
        return await self._db.scalar(
            select(Conversation.id).where(
                Conversation.chatwoot_account_id == account_id, Conversation.chatwoot_id == chatwoot_id
            )
        )

    async def find_contact_id(self, inbox_id: int, phone: str) -> int | None:
        stmt = (
            select(Conversation.chatwoot_contact_id)
            .where(
                Conversation.chatwoot_inbox_id == inbox_id,
                Conversation.phone == phone,
                Conversation.chatwoot_contact_id.is_not(None),
            )
            .order_by(Conversation.id.desc())
            .limit(1)
        )
        return await self._db.scalar(stmt)

    async def find_thread_chatwoot_id(self, inbox_id: int, phone: str) -> int | None:
        stmt = (
            select(Conversation.chatwoot_id)
            .where(Conversation.chatwoot_inbox_id == inbox_id, Conversation.phone == phone)
            .order_by(Conversation.id.desc())
            .limit(1)
        )
        return await self._db.scalar(stmt)

    async def insert_if_new(self, msg: ChatwootMessageIn, *, conversation_id: int) -> int | None:
        stmt = (
            pg_insert(Message)
            .values(**msg.row(conversation_id=conversation_id))
            .on_conflict_do_nothing(index_elements=["chatwoot_id"])
            .returning(Message.id)
        )
        message_id = (await self._db.execute(stmt)).scalar_one_or_none()
        if message_id is not None:
            await self._sync_attachments(message_id, msg.attachments)
        return message_id

    async def insert_owning_direction(self, msg: ChatwootMessageIn, *, conversation_id: int) -> int:
        """Override direction on conflict so a racing 'outgoing' echo can't mask the send's stamp."""
        return await self._upsert(msg.row(conversation_id=conversation_id), msg.attachments, columns=("direction",))

    async def insert_owning_sender(self, msg: ChatwootMessageIn, *, conversation_id: int, sent_by_user_id: UUID) -> int:
        """Override the sender on conflict so a racing webhook echo can't drop who replied."""
        row = msg.row(conversation_id=conversation_id) | {"sent_by_user_id": sent_by_user_id}
        return await self._upsert(row, msg.attachments, columns=("sent_by_user_id",))

    async def upsert_delivery(self, msg: ChatwootMessageIn, *, conversation_id: int) -> int:
        """Chatwoot webhooks carry source_id and content_attributes, never status; content/direction stay write-once."""
        return await self._upsert(
            msg.row(conversation_id=conversation_id), msg.attachments, columns=("external_id", "content_attributes")
        )

    async def _upsert(
        self, row: dict[str, Any], attachments: list[ChatwootAttachmentIn], *, columns: tuple[str, ...]
    ) -> int:
        insert_stmt = pg_insert(Message).values(**row)
        stmt = insert_stmt.on_conflict_do_update(
            index_elements=["chatwoot_id"],
            set_={
                **{c: insert_stmt.excluded[c] for c in columns},
                "updated_at": datetime.now(UTC),
            },
        ).returning(Message.id)
        message_id = (await self._db.execute(stmt)).scalar_one()
        await self._sync_attachments(message_id, attachments)
        return message_id

    async def _sync_attachments(self, message_id: int, attachments: list[ChatwootAttachmentIn]) -> None:
        if not attachments:
            return
        rows = [a.model_dump() | {"message_id": message_id} for a in attachments]
        stmt = (
            pg_insert(MessageAttachment).values(rows).on_conflict_do_nothing(index_elements=["chatwoot_attachment_id"])
        )
        await self._db.execute(stmt)
