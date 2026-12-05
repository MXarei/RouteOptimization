-- =============================================
-- RouteOptimization FULL SQL
-- Database name: RouteOptimization
-- Schema name:   RouteOptimization
-- =============================================
--
-- Superuser (optional create):
--   CREATE USER "RouteOptimization" WITH PASSWORD 'RouteOptimization';
--   CREATE DATABASE "RouteOptimization" OWNER "RouteOptimization";
--   \c RouteOptimization
--
-- Then run this file.

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

CREATE SCHEMA IF NOT EXISTS "RouteOptimization";

CREATE TABLE IF NOT EXISTS "RouteOptimization".scenarios (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            TEXT NOT NULL DEFAULT 'default',
    destination_lat DOUBLE PRECISION,
    destination_lng DOUBLE PRECISION,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS scenarios_name_uidx
    ON "RouteOptimization".scenarios (name);

CREATE TABLE IF NOT EXISTS "RouteOptimization".drivers (
    id          TEXT NOT NULL,
    scenario_id UUID NOT NULL REFERENCES "RouteOptimization".scenarios(id) ON DELETE CASCADE,
    lat         DOUBLE PRECISION NOT NULL,
    lng         DOUBLE PRECISION NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (scenario_id, id)
);

CREATE TABLE IF NOT EXISTS "RouteOptimization".passengers (
    id          TEXT NOT NULL,
    scenario_id UUID NOT NULL REFERENCES "RouteOptimization".scenarios(id) ON DELETE CASCADE,
    lat         DOUBLE PRECISION NOT NULL,
    lng         DOUBLE PRECISION NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (scenario_id, id)
);

CREATE TABLE IF NOT EXISTS "RouteOptimization".routes (
    id             BIGSERIAL PRIMARY KEY,
    scenario_id    UUID NOT NULL REFERENCES "RouteOptimization".scenarios(id) ON DELETE CASCADE,
    driver_id      TEXT NOT NULL,
    passenger_ids  TEXT[] NOT NULL DEFAULT '{}',
    distance_m     DOUBLE PRECISION NOT NULL DEFAULT 0,
    stops_json     JSONB NOT NULL DEFAULT '[]'::jsonb,
    path_json      JSONB NOT NULL DEFAULT '[]'::jsonb,
    path_is_road   BOOLEAN NOT NULL DEFAULT FALSE,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (scenario_id, driver_id),
    FOREIGN KEY (scenario_id, driver_id)
        REFERENCES "RouteOptimization".drivers(scenario_id, id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS "RouteOptimization".optimize_metrics (
    scenario_id  UUID PRIMARY KEY REFERENCES "RouteOptimization".scenarios(id) ON DELETE CASCADE,
    metrics_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO "RouteOptimization".scenarios (name)
VALUES ('default')
ON CONFLICT (name) DO NOTHING;

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'RouteOptimization') THEN
    EXECUTE 'ALTER ROLE "RouteOptimization" SET search_path TO "RouteOptimization", public';
  END IF;
END
$$;
