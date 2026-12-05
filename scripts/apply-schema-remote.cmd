@echo off
REM Apply RouteOptimization schema to local Postgres.

set PGHOST=localhost
set PGPORT=5432
set PGUSER=postgres
set PGPASSWORD=Abc#1234
set PGDATABASE=postgres

echo === Applying schema RouteOptimization on %PGHOST%:%PGPORT%/%PGDATABASE% ===
where psql >nul 2>&1
if errorlevel 1 (
  echo psql not found. Using Python instead...
  cd /d E:\Projects\Driver\apps\api
  if exist .venv\Scripts\python.exe (
    .venv\Scripts\python.exe ..\..\scripts\apply_schema.py
  ) else (
    python ..\..\scripts\apply_schema.py
  )
  goto :done
)

psql -v ON_ERROR_STOP=1 -h %PGHOST% -p %PGPORT% -U %PGUSER% -d %PGDATABASE% -f "%~dp0db\full-schema.sql"
if errorlevel 1 (
  echo Failed via psql. Trying Python...
  cd /d E:\Projects\Driver\apps\api
  if exist .venv\Scripts\python.exe (
    .venv\Scripts\python.exe ..\..\scripts\apply_schema.py
  ) else (
    python ..\..\scripts\apply_schema.py
  )
)

:done
echo.
echo Done. API connection:
echo postgresql+asyncpg://postgres:Abc%%231234@localhost:5432/postgres
echo Schema: RouteOptimization
pause
