# Ensure database on start (env + auto-create)

**Date:** 2026-12-06  
**Status:** Approved  
**Choice:** C — clearer `.env` fields + create DB/schema on Run

## Config (`apps/api/.env`)

```env
DB_HOST=localhost
DB_PORT=5432
DB_USER=postgres
DB_PASSWORD=...
DB_NAME=RouteOptimization
DATABASE_SCHEMA=RouteOptimization
```

If `DATABASE_URL` is set, it wins. Else URL is built from the fields above (password URL-encoded).

## On start (`ensure_db.py` via `start-all.cmd`)

1. Read settings  
2. Connect to maintenance DB `postgres`  
3. `CREATE DATABASE` if `DB_NAME` missing  
4. Apply `scripts/db/full-schema.sql`  
5. If Postgres down: warn and continue (JSON fallback)

## Non-goals

- Install PostgreSQL  
- Create server roles  
- Web UI for DB settings
