from abc import abstractmethod
from contextlib import AsyncExitStack
from typing import Protocol

from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.encryption import decrypt
from src.core.enums import IntegrationMode
from src.core.storage import FileStorage
from src.integrations.cdn.client import CdnClient
from src.integrations.chatwoot.client import ChatwootApiClient, ChatwootClients
from src.integrations.fakes import FakeChatwootClient, FakeFileStorage, FakeMainApi
from src.integrations.sellup.api import MainApi
from src.integrations.sellup.client import MainApiClient
from src.models import ChatwootAccount, Conversation, Message, MessageAttachment


class Integrations(Protocol):
    """The API and the worker build their outside clients here, so both always get one consistent family."""

    @abstractmethod
    async def create_chatwoot(self, session: AsyncSession) -> ChatwootClients: ...

    @abstractmethod
    def create_main_api(self) -> MainApi: ...

    @abstractmethod
    def create_storage(self) -> FileStorage: ...

    @abstractmethod
    async def aclose(self) -> None: ...


class LiveIntegrations(Integrations):
    """Talks to the real Chatwoot, SellUp and AWS, each client built from settings or its account row."""

    def __init__(self) -> None:
        self._stack = AsyncExitStack()

    async def create_chatwoot(self, session: AsyncSession) -> ChatwootClients:
        """Built once at startup; an account added later needs a restart."""
        accounts = (await session.execute(select(ChatwootAccount))).scalars().all()
        clients = {account.id: ChatwootApiClient.from_account(account) for account in accounts}
        for client in clients.values():
            self._stack.push_async_callback(client.aclose)
        return clients

    def create_main_api(self) -> MainApi:
        client = MainApiClient.from_settings()
        self._stack.push_async_callback(client.aclose)
        return client

    def create_storage(self) -> FileStorage:
        return CdnClient.from_settings()

    async def aclose(self) -> None:
        await self._stack.aclose()


class FakeIntegrations(Integrations):
    """In-memory stand-ins, so the whole stack runs locally with no Chatwoot, SellUp or AWS reachable."""

    def __init__(self) -> None:
        self._redis = Redis.from_url(settings.redis_url)

    async def create_chatwoot(self, session: AsyncSession) -> ChatwootClients:
        """Fake ids continue above every Chatwoot id already stored, whichever process, run or mode wrote it."""
        stored_max = select(
            func.coalesce(
                func.greatest(
                    select(func.max(Message.chatwoot_id)).scalar_subquery(),
                    select(func.max(MessageAttachment.chatwoot_attachment_id)).scalar_subquery(),
                    select(func.max(Conversation.chatwoot_id)).scalar_subquery(),
                    select(func.max(Conversation.chatwoot_contact_id)).scalar_subquery(),
                ),
                0,
            )
        )
        await self._redis.zadd(FakeChatwootClient.ID_KEY, {"next": await session.scalar(stored_max)}, gt=True)
        accounts = (await session.execute(select(ChatwootAccount))).scalars().all()
        return {
            account.id: FakeChatwootClient(
                account_id=account.id,
                agent_id=account.agent_id,
                webhook_secret=decrypt(account.webhook_secret),
                ids=self._redis,
            )
            for account in accounts
        }

    def create_main_api(self) -> MainApi:
        return FakeMainApi()

    def create_storage(self) -> FileStorage:
        return FakeFileStorage(base_url=settings.manuals.cdn_url)

    async def aclose(self) -> None:
        await self._redis.aclose()


INTEGRATIONS: dict[IntegrationMode, type[Integrations]] = {
    IntegrationMode.LIVE: LiveIntegrations,
    IntegrationMode.FAKE: FakeIntegrations,
}
