from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.core.config import settings

engine = create_async_engine(settings.database_url, echo=False, connect_args={"server_settings": {"jit": "off"}})
async_session = async_sessionmaker(engine, expire_on_commit=False)
