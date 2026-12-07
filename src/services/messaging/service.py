from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.enums import CallOutcome, MessageDirection, MessageStatus, TemplateStage
from src.core.exceptions import (
    AlreadySentError,
    ChatwootApiError,
    MessageRuleNotFoundError,
    NotFoundError,
    PermanentChatwootApiError,
)
from src.integrations.chatwoot.client import ChatwootClients
from src.integrations.chatwoot.schemas import TemplateParams
from src.models import Conversation, Credential, MessageRule, Order, TemplateDispatch
from src.services.clicks.schemas import ClickToken, OrderToken
from src.services.message_rules.repository import MessageRuleRepository
from src.services.messaging.due import DueFinder
from src.services.messaging.params import button_url, processed_params
from src.services.messaging.repository import MessageRepository
from src.services.messaging.schemas import ChatwootMessageIn, DueItem, MessageOptionOut, OrderMessageIn

logger = structlog.get_logger()


class MessagingService:
    SEND_WINDOW_START_HOUR_UTC = 6
    SEND_WINDOW_END_HOUR_UTC = 18
    IN_FLIGHT = timedelta(minutes=10)

    def __init__(self, session: AsyncSession, *, clients: ChatwootClients) -> None:
        self._session = session
        self._clients = clients
        self._messages = MessageRepository(session)
        self._rules = MessageRuleRepository(session)

    async def send(self, *, item: DueItem) -> None:
        rule = await self._rule(item)
        if not self._can_send_now(rule, datetime.now(UTC)):
            return
        if (msg := await self._claim(item)) is not None:
            await self._deliver(item, rule, msg)

    async def send_now(self, *, item: DueItem) -> None:
        """A person asked for this send, so the rule's weekdays and send window do not gate it."""
        rule = await self._rule(item)
        if (msg := await self._claim(item)) is None:
            raise AlreadySentError
        await self._deliver(item, rule, msg)

    async def retry(self, *, dispatch_id: int) -> None:
        """A FAILED row is taken over by _claim, so a retry is a plain send; anything else is left alone."""
        dispatch = await self._session.get_one(TemplateDispatch, dispatch_id)
        order = await self._session.get_one(Order, dispatch.order_id)
        rule = await self._rules.find_for_product(order.credential_id, dispatch.stage, dispatch.product_id)
        if rule is None:
            return
        item = await DueFinder(self._session).find_for_line(dispatch.order_id, dispatch.product_id, rule=rule)
        if item is not None:
            await self.send(item=replace(item, triggered_by_user_id=dispatch.triggered_by_user_id))

    async def send_message(
        self, *, credential_ids: list[UUID], caller_id: UUID, order_id: UUID, data: OrderMessageIn
    ) -> None:
        order = await self._order(credential_ids, order_id)
        rule = await self._rules.find_for_product(order.credential_id, data.stage, data.product_id)
        if rule is None:
            raise NotFoundError(f"no enabled {data.stage} message rule for this product")
        item = await DueFinder(self._session).find_for_line(order_id, data.product_id, rule=rule)
        if item is None:
            raise NotFoundError("order line not found or has no phone")
        await self.send_now(item=replace(item, triggered_by_user_id=caller_id))

    async def message_options(
        self, *, credential_ids: list[UUID], order_id: UUID, product_id: UUID
    ) -> list[MessageOptionOut]:
        """The call panel filters by outcome; the send route never learns the outcome, so it cannot."""
        offered = {
            TemplateStage.CALL_FOLLOWUP: [o for o in CallOutcome if o is not CallOutcome.UNHAPPY],
            TemplateStage.UNHAPPY: [CallOutcome.UNHAPPY],
        }
        order = await self._order(credential_ids, order_id)
        sent = await self._messages.sent_at_by_stage(order_id)
        finder = DueFinder(self._session)
        options = []
        for stage, outcomes in offered.items():
            rule = await self._rules.find_for_product(order.credential_id, stage, product_id)
            if rule is None:
                continue
            item = await finder.find_for_line(order_id, product_id, rule=rule)
            if item is None:
                continue
            preview = rule.template.render(
                order_external_id=item.order_external_id,
                credential_name=item.credential_name,
                **processed_params(rule, item).body,
            )
            options.append(
                MessageOptionOut(
                    stage=stage,
                    name=rule.name,
                    preview=preview,
                    header_url=rule.media_url,
                    outcomes=outcomes,
                    sent_at=sent.get(stage),
                )
            )
        return options

    async def resend(self, *, credential_ids: list[UUID], caller_id: UUID, dispatch_id: int) -> None:
        dispatch = await self._messages.find_dispatch(dispatch_id, credential_ids=credential_ids)
        if dispatch is None:
            raise NotFoundError("dispatch not found")
        if dispatch.status == MessageStatus.PENDING and dispatch.updated_at > _utc_naive() - self.IN_FLIGHT:
            raise AlreadySentError
        if dispatch.status in (MessageStatus.SENT, MessageStatus.PENDING):
            await self._reconcile(dispatch)
        await self.send_message(
            credential_ids=credential_ids,
            caller_id=caller_id,
            order_id=dispatch.order_id,
            data=OrderMessageIn(stage=dispatch.stage, product_id=dispatch.product_id),
        )

    async def _rule(self, item: DueItem) -> MessageRule:
        rule = await self._rules.get(item.message_rule_id)
        if rule is None or not rule.enabled:
            raise MessageRuleNotFoundError(f"message rule {item.message_rule_id} not found or disabled")
        return rule

    async def _deliver(self, item: DueItem, rule: MessageRule, msg: TemplateDispatch) -> None:
        """Failures before the message call leave nothing sent; after it, only a 4xx proves nothing went out."""
        template = rule.template
        try:
            item = replace(
                item,
                click_token=ClickToken(dispatch_id=msg.id, pnk=item.pnk).sign() if item.pnk else None,
                order_token=OrderToken(dispatch_id=msg.id, storefront=item.storefront_url).sign()
                if item.storefront_url
                else None,
            )
            processed = processed_params(rule, item)
            content = template.render(
                order_external_id=item.order_external_id,
                credential_name=item.credential_name,
                **processed.body,
            )
            api = self._clients[item.chatwoot_account_id]
            contact_id = await self._messages.find_contact_id(
                item.chatwoot_inbox_id, item.phone
            ) or await api.find_or_create_contact(
                phone=item.phone,
                name=item.customer_name,
                inbox_id=item.chatwoot_inbox_id,
            )
            conversation = await api.create_conversation(
                source_id=item.wa_id,
                contact_id=contact_id,
                inbox_id=item.chatwoot_inbox_id,
            )
        except BaseException as exc:
            await self._mark(msg, status=MessageStatus.FAILED, last_error=_error_detail(exc))
            raise
        try:
            message = await api.create_message(
                conversation_id=conversation.id,
                content=content,
                template_params=TemplateParams(
                    name=template.name,
                    category=template.category,
                    language=template.language,
                    processed_params=processed,
                ),
            )
        except BaseException as exc:
            status = MessageStatus.FAILED if _is_rejected(exc) else MessageStatus.PENDING
            await self._mark(
                msg, status=status, chatwoot_conversation_id=str(conversation.id), last_error=_error_detail(exc)
            )
            raise

        conversation_id = conversation.id
        local_conv_id = await self._link_conversation(conversation_id, item)
        await self._mark(
            msg,
            status=MessageStatus.SENT,
            chatwoot_conversation_id=str(conversation_id),
            conversation_id=local_conv_id,
            chatwoot_message_id=message["id"],
            button_url=button_url(template, processed),
            header_url=rule.media_url,
        )
        await self._persist_sent_message(message, local_conv_id)
        logger.info(
            "send.sent",
            template=item.template_name,
            order=item.order_id,
            product=item.product_id,
            to=item.phone,
            conv=conversation_id,
        )

    def _can_send_now(self, rule: MessageRule, now: datetime) -> bool:
        within_window = (
            not rule.enforce_send_window or self.SEND_WINDOW_START_HOUR_UTC <= now.hour < self.SEND_WINDOW_END_HOUR_UTC
        )
        return rule.is_allowed_weekday(now) and within_window

    async def _link_conversation(self, chatwoot_id: int, item: DueItem) -> int:
        """One Chatwoot conversation per contact carries every order, so order_id follows the latest send."""
        await self._session.execute(
            pg_insert(Conversation)
            .values(
                chatwoot_account_id=item.chatwoot_account_id,
                chatwoot_id=chatwoot_id,
                chatwoot_inbox_id=item.chatwoot_inbox_id,
                phone=item.phone,
                customer_id=item.customer_id,
                order_id=item.order_id,
                last_message_at=datetime.now(UTC),
            )
            .on_conflict_do_update(
                index_elements=["chatwoot_account_id", "chatwoot_id"],
                set_={
                    "customer_id": func.coalesce(Conversation.customer_id, item.customer_id),
                    "phone": func.coalesce(Conversation.phone, item.phone),
                    "order_id": item.order_id,
                },
            )
        )
        return await self._session.scalar(
            select(Conversation.id).where(
                Conversation.chatwoot_account_id == item.chatwoot_account_id, Conversation.chatwoot_id == chatwoot_id
            )
        )

    async def _persist_sent_message(self, message: dict, conversation_id: int) -> None:
        msg = ChatwootMessageIn.model_validate(message)
        msg.direction = MessageDirection.TEMPLATE
        await self._messages.insert_owning_direction(msg, conversation_id=conversation_id)
        await self._session.commit()

    async def _order(self, credential_ids: list[UUID], order_id: UUID) -> Order:
        order = await self._messages.find_order(order_id, credential_ids=credential_ids)
        if order is None:
            raise NotFoundError("order not found")
        return order

    async def _reconcile(self, dispatch: TemplateDispatch) -> None:
        """Chatwoot is the source of truth for a send whose verdict never reached us."""
        sent = await self._sent_message(dispatch)
        if sent.get("source_id"):
            await self._confirm(dispatch, sent)
            raise AlreadySentError
        dispatch.status = MessageStatus.FAILED
        dispatch.last_error = (sent.get("content_attributes") or {}).get("external_error") or (
            "unconfirmed: no delivery info in Chatwoot"
        )
        await self._session.commit()

    async def _sent_message(self, dispatch: TemplateDispatch) -> dict:
        """A send cut off before its conversation id was stored is looked for in the customer's thread on the inbox."""
        order = await self._session.get_one(Order, dispatch.order_id)
        credential = await self._session.get_one(Credential, order.credential_id)
        if not dispatch.chatwoot_conversation_id:
            thread = await self._messages.find_thread_chatwoot_id(credential.chatwoot_inbox_id, dispatch.to_number)
            if thread is None:
                return {}
            dispatch.chatwoot_conversation_id = str(thread)
        api = self._clients[credential.chatwoot_account_id]
        messages = await api.list_messages(int(dispatch.chatwoot_conversation_id))
        if dispatch.chatwoot_message_id:
            return next((m for m in messages if m.get("id") == dispatch.chatwoot_message_id), {})
        tag = f"[Order_id: {order.external_id}]"
        since = dispatch.sent_at.replace(tzinfo=UTC).timestamp()
        return next(
            (
                m
                for m in messages
                if m["message_type"] == 1
                and m["content"] is not None
                and tag in m["content"]
                and m["created_at"] >= since
            ),
            {},
        )

    async def _confirm(self, dispatch: TemplateDispatch, sent: dict) -> None:
        order = await self._session.get_one(Order, dispatch.order_id)
        credential = await self._session.get_one(Credential, order.credential_id)
        conversation_id = await self._messages.find_conversation_id(
            credential.chatwoot_account_id, int(dispatch.chatwoot_conversation_id)
        )
        if conversation_id is not None:
            msg = ChatwootMessageIn.model_validate(sent)
            msg.direction = MessageDirection.TEMPLATE
            await self._messages.upsert_delivery(msg, conversation_id=conversation_id)
        dispatch.status = MessageStatus.SENT
        dispatch.chatwoot_message_id = sent["id"]
        dispatch.conversation_id = conversation_id
        dispatch.last_error = None
        await self._session.commit()

    async def _claim(self, item: DueItem) -> TemplateDispatch | None:
        """Only a FAILED row is taken over; a PENDING one is in flight or in doubt, and resending it risks a duplicate."""
        result = await self._session.execute(
            pg_insert(TemplateDispatch)
            .values(
                order_id=item.order_id,
                product_id=item.product_id,
                template_name=item.template_name,
                stage=item.stage,
                to_number=item.phone,
                status=MessageStatus.PENDING,
                attempts=1,
                triggered_by_user_id=item.triggered_by_user_id,
            )
            .on_conflict_do_update(
                index_elements=["order_id", "stage"],
                set_={
                    "product_id": item.product_id,
                    "template_name": item.template_name,
                    "to_number": item.phone,
                    "triggered_by_user_id": item.triggered_by_user_id,
                    "attempts": TemplateDispatch.attempts + 1,
                    "updated_at": datetime.now(UTC).replace(tzinfo=None),
                },
                where=TemplateDispatch.status == MessageStatus.FAILED,
            )
            .returning(TemplateDispatch)
        )
        await self._session.commit()
        return result.scalar_one_or_none()

    async def _mark(
        self,
        msg: TemplateDispatch,
        *,
        status: MessageStatus,
        chatwoot_conversation_id: str | None = None,
        conversation_id: int | None = None,
        chatwoot_message_id: int | None = None,
        button_url: str | None = None,
        header_url: str | None = None,
        last_error: str | None = None,
    ) -> None:
        msg.status = status
        msg.chatwoot_conversation_id = chatwoot_conversation_id
        msg.conversation_id = conversation_id
        msg.chatwoot_message_id = chatwoot_message_id
        msg.button_url = button_url
        msg.header_url = header_url
        msg.last_error = last_error
        await self._session.commit()


def _is_rejected(exc: BaseException) -> bool:
    """Only a permanent 4xx proves Chatwoot refused the message; a slow 422 may still have sent it."""
    return isinstance(exc, PermanentChatwootApiError)


def _utc_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _error_detail(exc: BaseException) -> str:
    return str(exc) if isinstance(exc, ChatwootApiError) else repr(exc)
