from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.core.config import settings
from src.core.database import async_session
from src.core.error_handlers import register_exception_handlers
from src.core.logging import LoggingContextMiddleware, configure_logging
from src.core.monitoring import init_better_stack
from src.core.redis import RedisManager, create_arq_redis
from src.events.event_publisher import EventPublisher
from src.integrations.factory import INTEGRATIONS
from src.integrations.sellup.client import CachedMainApiClient
from src.services.calls.router import router as calls_router
from src.services.clicks.router import router as clicks_router
from src.services.confirmations.router import router as confirmations_router
from src.services.conversations.router import router as conversations_router
from src.services.credentials.router import router as credentials_router
from src.services.customers.router import router as customers_router
from src.services.manuals.router import router as manuals_router
from src.services.message_rules.router import router as message_rules_router
from src.services.messaging.router import router as messaging_router
from src.services.statistics.router import router as statistics_router
from src.services.syncer.router import router
from src.services.templates.router import router as templates_router
from src.services.vouchers.router import router as vouchers_router
from src.services.webhooks.router import router as webhook_router

init_better_stack()
configure_logging(env=settings.environment)


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with AsyncExitStack() as stack:
        stack.push_async_callback(RedisManager().aclose)
        app.state.arq_redis = await create_arq_redis()
        stack.push_async_callback(app.state.arq_redis.aclose)
        app.state.publisher = EventPublisher(app.state.arq_redis)
        integrations = INTEGRATIONS[settings.integrations]()
        stack.push_async_callback(integrations.aclose)
        async with async_session() as session:
            app.state.chatwoot = await integrations.create_chatwoot(session)
        app.state.main_api = CachedMainApiClient(integrations.create_main_api(), RedisManager())
        app.state.cdn = integrations.create_storage()
        yield


app = FastAPI(
    lifespan=lifespan,
    docs_url="/docs" if settings.environment == "development" else None,
    redoc_url="/redoc" if settings.environment == "development" else None,
    openapi_url="/openapi.json" if settings.environment == "development" else None,
)


app.add_middleware(LoggingContextMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
    max_age=3600,
)

register_exception_handlers(app)

app.include_router(router)
app.include_router(credentials_router)
app.include_router(webhook_router)
app.include_router(conversations_router)
app.include_router(statistics_router)
app.include_router(templates_router)
app.include_router(message_rules_router)
app.include_router(manuals_router)
app.include_router(calls_router)
app.include_router(confirmations_router)
app.include_router(vouchers_router)
app.include_router(messaging_router)
app.include_router(customers_router)
app.include_router(clicks_router)
