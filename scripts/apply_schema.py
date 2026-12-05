"""Apply scripts/db/full-schema.sql using DATABASE_URL / defaults."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
API_DIR = ROOT / "apps" / "api"
SQL_FILE = ROOT / "scripts" / "db" / "full-schema.sql"

load_dotenv(API_DIR / ".env")

# Prefer sync URL for psycopg2
raw = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://postgres:Abc%231234@localhost:5432/postgres",
)
sync_url = raw.replace("postgresql+asyncpg://", "postgresql://")


def main() -> int:
    import psycopg2

    sql = SQL_FILE.read_text(encoding="utf-8")
    print(f"Connecting: {sync_url.split('@')[-1]}")
    conn = psycopg2.connect(sync_url)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
        print("Schema RouteOptimization applied successfully.")
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
