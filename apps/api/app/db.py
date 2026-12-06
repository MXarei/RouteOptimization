"""Database engine / session for RouteOptimization schema."""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

_API_DIR = Path(__file__).resolve().parents[1]
load_dotenv(_API_DIR / ".env")

DEFAULT_HOST = "localhost"
DEFAULT_PORT = "5432"
DEFAULT_USER = "postgres"
DEFAULT_PASSWORD = "Abc#1234"
DEFAULT_DB = "RouteOptimization"
DEFAULT_SCHEMA = "RouteOptimization"


def _build_url_from_parts() -> str:
    host = (os.getenv("DB_HOST") or DEFAULT_HOST).strip()
    port = (os.getenv("DB_PORT") or DEFAULT_PORT).strip()
    user = (os.getenv("DB_USER") or DEFAULT_USER).strip()
    password = os.getenv("DB_PASSWORD")
    if password is None:
        password = DEFAULT_PASSWORD
    db_name = (os.getenv("DB_NAME") or DEFAULT_DB).strip() or DEFAULT_DB
    return (
        f"postgresql+asyncpg://{quote_plus(user)}:{quote_plus(password)}"
        f"@{host}:{port}/{db_name}"
    )


@lru_cache
def get_database_url() -> str:
    explicit = (os.getenv("DATABASE_URL") or "").strip()
    if explicit:
        return explicit
    return _build_url_from_parts()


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
