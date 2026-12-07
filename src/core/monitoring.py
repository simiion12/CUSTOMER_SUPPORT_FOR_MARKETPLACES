import sentry_sdk
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.starlette import StarletteIntegration

from src.core.config import settings

capture_exception = sentry_sdk.capture_exception


def init_better_stack():
    """Initialize Better Stack error tracking."""
    if not settings.better_stack_dsn:
        return

    sentry_sdk.init(
        dsn=settings.better_stack_dsn,
        environment=settings.environment,
        integrations=[
            StarletteIntegration(transaction_style="endpoint"),
            FastApiIntegration(transaction_style="endpoint"),
        ],
    )
