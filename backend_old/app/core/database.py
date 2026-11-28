from contextlib import contextmanager
from typing import AsyncGenerator
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import declarative_base, scoped_session, sessionmaker
from app.core.config import settings

# Engine with PgBouncer transaction mode compatibility (Async)
engine = create_async_engine(
    settings.ASYNC_DATABASE_URL,
    echo=False,
    pool_pre_ping=True,
    pool_recycle=120,
    pool_size=10,
    max_overflow=20,
    connect_args={
        "statement_cache_size": 0,
        "prepared_statement_cache_size": 0,
    },
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)

# Synchronous Engine & Scoped Session for legacy service layer compatibility
sync_engine = create_engine(
    settings.SYNC_DATABASE_URL,
    echo=False,
    pool_pre_ping=True,
    pool_recycle=120,
    pool_size=10,
    max_overflow=20,
)

SyncSessionLocal = sessionmaker(
    bind=sync_engine,
    autoflush=False,
    expire_on_commit=False,
)

SyncScopedSession = scoped_session(SyncSessionLocal)

Base = declarative_base()
Base.query = SyncScopedSession.query_property()


@contextmanager
def session_scope():
    """Контекст для воркеров и скриптов: закрывает scoped-сессию текущего потока."""
    try:
        yield SyncScopedSession
    finally:
        SyncScopedSession.remove()


def create_all_tables() -> None:
    """Создаёт отсутствующие таблицы всех моделей (для скриптов первичной настройки)."""
    import app.models  # noqa: F401  (регистрирует модели в Base.metadata)

    Base.metadata.create_all(sync_engine)


async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


# Alias for dependency injection
get_async_db = get_async_session
