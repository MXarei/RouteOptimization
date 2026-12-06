"""
Ensure PostgreSQL database + RouteOptimization schema exist.

Reads apps/api/.env:
  DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME, DATABASE_SCHEMA
  or DATABASE_URL (wins for connection parts)

Steps:
  1) Connect to maintenance DB (postgres)
  2) CREATE DATABASE if missing
  3) Apply scripts/db/full-schema.sql on target DB
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from urllib.parse import quote_plus, unquote, urlparse

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
API_DIR = ROOT / "apps" / "api"
SQL_FILE = ROOT / "scripts" / "db" / "full-schema.sql"

load_dotenv(API_DIR / ".env")

DEFAULT_HOST = "localhost"
DEFAULT_PORT = "5432"
DEFAULT_USER = "postgres"
DEFAULT_PASSWORD = "Abc#1234"
DEFAULT_DB = "RouteOptimization"
DEFAULT_SCHEMA = "RouteOptimization"
MAINTENANCE_DB = "postgres"


def _settings() -> dict[str, str]:
    url = (os.getenv("DATABASE_URL") or "").strip()
    host = (os.getenv("DB_HOST") or "").strip()
    port = (os.getenv("DB_PORT") or "").strip()
    user = (os.getenv("DB_USER") or "").strip()
    password = os.getenv("DB_PASSWORD")
    db_name = (os.getenv("DB_NAME") or "").strip()
    schema = (os.getenv("DATABASE_SCHEMA") or DEFAULT_SCHEMA).strip() or DEFAULT_SCHEMA

    if url:
        # postgresql+asyncpg://user:pass@host:port/dbname
        normalized = url.replace("postgresql+asyncpg://", "postgresql://", 1)
        parsed = urlparse(normalized)
        host = host or (parsed.hostname or DEFAULT_HOST)
        port = port or str(parsed.port or DEFAULT_PORT)
        user = user or (unquote(parsed.username or DEFAULT_USER))
        if password is None:
            password = unquote(parsed.password or DEFAULT_PASSWORD)
        path_db = (parsed.path or "").lstrip("/")
        db_name = db_name or path_db or DEFAULT_DB
    else:
        host = host or DEFAULT_HOST
        port = port or DEFAULT_PORT
        user = user or DEFAULT_USER
        if password is None:
            password = DEFAULT_PASSWORD
        db_name = db_name or DEFAULT_DB

    # If URL still pointed at maintenance db but DB_NAME is set, prefer DB_NAME
    env_db = (os.getenv("DB_NAME") or "").strip()
    if env_db:
        db_name = env_db

    if db_name.lower() == MAINTENANCE_DB and not env_db:
        # Avoid treating system DB as app DB when only legacy URL to /postgres exists
        db_name = DEFAULT_DB

    return {
        "host": host,
        "port": str(port),
        "user": user,
        "password": password if password is not None else DEFAULT_PASSWORD,
        "db_name": db_name,
        "schema": schema,
    }


def _sync_url(host: str, port: str, user: str, password: str, database: str) -> str:
    return (
        f"postgresql://{quote_plus(user)}:{quote_plus(password)}"
        f"@{host}:{port}/{database}"
    )


def main() -> int:
    import psycopg2
    from psycopg2 import sql

    if not SQL_FILE.is_file():
        print(f"ERROR: missing {SQL_FILE}", file=sys.stderr)
        return 1

    cfg = _settings()
    host, port, user, password = cfg["host"], cfg["port"], cfg["user"], cfg["password"]
    db_name, schema = cfg["db_name"], cfg["schema"]

    print(f"DB ensure: {user}@{host}:{port}  target={db_name}  schema={schema}")

    maint_url = _sync_url(host, port, user, password, MAINTENANCE_DB)
    try:
        conn = psycopg2.connect(maint_url)
    except Exception as exc:  # noqa: BLE001
        print(f"WARNING: cannot connect to PostgreSQL ({exc})")
        print("Continuing without DB (app will use JSON fallback).")
        return 0

    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,))
            exists = cur.fetchone() is not None
            if not exists:
                print(f"Creating database \"{db_name}\" ...")
                cur.execute(
                    sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db_name))
                )
                print(f"Database \"{db_name}\" created.")
            else:
                print(f"Database \"{db_name}\" already exists.")
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR creating database: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()

    target_url = _sync_url(host, port, user, password, db_name)
    sql_text = SQL_FILE.read_text(encoding="utf-8")
    conn2 = None
    try:
        conn2 = psycopg2.connect(target_url)
        conn2.autocommit = True
        with conn2.cursor() as cur:
            cur.execute(sql_text)
            cur.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = %s
                ORDER BY table_name
                """,
                (schema,),
            )
            tables = [row[0] for row in cur.fetchall()]
        print(f"Schema applied on database \"{db_name}\".")
        print(f"Verified schema \"{schema}\" tables: {', '.join(tables) or '(none)'}")
        print(
            f"In DataGrip: Host={host} Port={port} Database={db_name} "
            f"User={user} — then open schema \"{schema}\"."
        )
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR applying schema: {exc}", file=sys.stderr)
        return 1
    finally:
        if conn2 is not None:
            conn2.close()


if __name__ == "__main__":
    raise SystemExit(main())
