@echo off
REM Existing local PostgreSQL (no Docker).
REM Edit admin PG* if needed, then run this script.

set PGHOST=localhost
set PGPORT=5432
set PGUSER=postgres
set PGPASSWORD=postgres
set PGDATABASE=postgres

set APP_DB=RouteOptimization
set APP_USER=RouteOptimization
set APP_PASSWORD=RouteOptimization

echo === Creating role/db for RouteOptimization ===
psql -v ON_ERROR_STOP=1 -c "DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '%APP_USER%') THEN CREATE USER \"%APP_USER%\" WITH PASSWORD '%APP_PASSWORD%'; END IF; END $$;"

psql -v ON_ERROR_STOP=1 -c "SELECT 1 FROM pg_database WHERE datname='%APP_DB%'" | findstr /C:"1" >nul
if errorlevel 1 (
  psql -v ON_ERROR_STOP=1 -c "CREATE DATABASE \"%APP_DB%\" OWNER \"%APP_USER%\";"
)

set PGDATABASE=%APP_DB%
set PGUSER=%APP_USER%
set PGPASSWORD=%APP_PASSWORD%

echo === Applying schema ===
psql -v ON_ERROR_STOP=1 -d "%APP_DB%" -U "%APP_USER%" -f "%~dp0db\init.sql"
if errorlevel 1 (
  echo Schema apply failed.
  pause
  exit /b 1
)

echo.
echo ============================================
echo Done.
echo Connection URL:
echo postgresql://%APP_USER%:%APP_PASSWORD%@%PGHOST%:%PGPORT%/%APP_DB%
echo ============================================
pause
