import os
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.core.enums import IntegrationMode


class ChatwootSettings(BaseSettings):
    base_url: str

    model_config = SettingsConfigDict(
        env_prefix="CHATWOOT_",
        env_file=None,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


class AwsSettings(BaseSettings):
    access_key_id: str
    secret_access_key: str
    default_region: str

    model_config = SettingsConfigDict(
        env_prefix="AWS_",
        env_file=None,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


class ManualsSettings(BaseSettings):
    bucket: str
    cdn_url: str
    distribution_id: str

    model_config = SettingsConfigDict(
        env_prefix="MANUALS_",
        env_file=None,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


class Settings(BaseSettings):
    # Database
    database_url: str
    db_echo: bool  # false in prod

    # Redis
    redis_url: str

    # Cognito
    cognito_region: str
    cognito_user_pool_id: str

    # App
    debug: bool = False
    environment: str
    agent_service_secret: str
    click_token_secret: str
    encryption_key: str
    frontend_url: str
    main_api_url: str
    better_stack_dsn: str | None = None
    integrations: IntegrationMode = IntegrationMode.LIVE

    chatwoot: ChatwootSettings = Field(default_factory=ChatwootSettings)
    aws: AwsSettings = Field(default_factory=AwsSettings)
    manuals: ManualsSettings = Field(default_factory=ManualsSettings)

    model_config = SettingsConfigDict(
        env_file=None,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    env = os.getenv("ENVIRONMENT", "development")
    env_files = {
        "development": ".env",
    }
    candidate = env_files.get(env)

    if candidate and os.path.exists(candidate):
        # Load into os.environ so nested BaseSettings (e.g. ChatwootSettings)
        # picked up via default_factory see the same values.
        from dotenv import load_dotenv

        load_dotenv(candidate, override=False)
    return Settings()


settings = get_settings()
