"""Database engine / session for RouteOptimization schema."""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

_API_DIR = Path(__file__).resolve().parents[1]
load_dotenv(_API_DIR / ".env")

DEFAULT_URL = (
    "postgresql+asyncpg://postgres:Abc%231234@localhost:5432/postgres"
)
DEFAULT_SCHEMA = "RouteOptimization"


@lru_cache
def get_database_url() -> str:
    return os.getenv("DATABASE_URL", DEFAULT_URL).strip()


@lru_cache
def get_schema() -> str:
    return os.getenv("DATABASE_SCHEMA", DEFAULT_SCHEMA).strip() or DEFAULT_SCHEMA


def _make_engine():
    return create_async_engine(
        get_database_url(),
        echo=False,
        pool_pre_ping=True,
        # Fail fast if DB host is unreachable (avoid long Windows 10060 waits)
        connect_args={"timeout": 3},
        pool_size=5,
        max_overflow=5,
    )


engine = _make_engine()

SessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as session:
        # Ensure unqualified names resolve to our schema
        schema = get_schema()
        await session.execute(text(f'SET search_path TO "{schema}", public'))
        yield session


async def ping_db() -> bool:
    try:
        async with SessionLocal() as session:
            await session.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
