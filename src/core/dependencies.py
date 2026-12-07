from collections.abc import AsyncGenerator

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import async_session
from src.core.redis import RedisManager, get_redis_manager
from src.events.event_publisher import EventPublisher
from src.integrations.cdn.client import CdnClient
from src.integrations.chatwoot.client import ChatwootClients
from src.integrations.sellup.client import MainApiClient
from src.services.calls.service import CallService
from src.services.clicks.service import ClickService
from src.services.confirmations.service import ConfirmationService
from src.services.conversations.service import ConversationService
from src.services.customers.service import CustomerService
from src.services.manuals.service import ManualService
from src.services.message_rules.service import MessageRuleService
from src.services.messaging.service import MessagingService
from src.services.statistics.service import StatisticsService
from src.services.templates.service import TemplateService
from src.services.vouchers.service import VoucherService


async def get_db() -> AsyncGenerator[AsyncSession]:
    async with async_session() as session:
        yield session


def get_publisher(request: Request) -> EventPublisher:
    return request.app.state.publisher


def get_main_api(request: Request) -> MainApiClient:
    return request.app.state.main_api


def get_chatwoot(request: Request) -> ChatwootClients:
    return request.app.state.chatwoot


def get_cdn(request: Request) -> CdnClient:
    return request.app.state.cdn


def get_conversation_service(
    db: AsyncSession = Depends(get_db),
    chatwoot: ChatwootClients = Depends(get_chatwoot),
    redis: RedisManager = Depends(get_redis_manager),
) -> ConversationService:
    return ConversationService(db, clients=chatwoot, redis=redis)


def get_click_service(
    redis: RedisManager = Depends(get_redis_manager),
    publisher: EventPublisher = Depends(get_publisher),
) -> ClickService:
    return ClickService(redis, publisher)


def get_statistics_service(db: AsyncSession = Depends(get_db)) -> StatisticsService:
    return StatisticsService(db)


def get_message_rule_service(db: AsyncSession = Depends(get_db)) -> MessageRuleService:
    return MessageRuleService(db)


def get_manual_service(db: AsyncSession = Depends(get_db), cdn: CdnClient = Depends(get_cdn)) -> ManualService:
    return ManualService(db, cdn=cdn)


def get_template_service(db: AsyncSession = Depends(get_db)) -> TemplateService:
    return TemplateService(db)


def get_customer_service(db: AsyncSession = Depends(get_db)) -> CustomerService:
    return CustomerService(db)


def get_call_service(db: AsyncSession = Depends(get_db)) -> CallService:
    return CallService(db)


def get_voucher_service(
    db: AsyncSession = Depends(get_db), main_api: MainApiClient = Depends(get_main_api)
) -> VoucherService:
    return VoucherService(db, main_api=main_api)


def get_messaging_service(
    db: AsyncSession = Depends(get_db), chatwoot: ChatwootClients = Depends(get_chatwoot)
) -> MessagingService:
    return MessagingService(db, clients=chatwoot)


def get_confirmation_service(
    db: AsyncSession = Depends(get_db), publisher: EventPublisher = Depends(get_publisher)
) -> ConfirmationService:
    return ConfirmationService(db, publisher=publisher)
