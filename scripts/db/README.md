# RouteOptimization — Database setup (PostgreSQL)

## Option A — Docker

```bat
cd /d E:\Projects\Driver
scripts\setup-db.cmd
```

Connection URL:

```text
postgresql://RouteOptimization:RouteOptimization@localhost:5433/RouteOptimization
```

If you previously created the old DB volume:

```bat
docker compose -f docker-compose.db.yml down -v
scripts\setup-db.cmd
```

## Option B — Existing PostgreSQL

```bat
scripts\setup-db-psql.cmd
```

## Schema file

- Database: `RouteOptimization`
- Schema: `RouteOptimization` (not `public`)
- Tables: `RouteOptimization.scenarios`, `.drivers`, `.passengers`, `.routes`, `.optimize_metrics`

Files:
- `scripts/db/init.sql`
- `scripts/db/full-schema.sql`
