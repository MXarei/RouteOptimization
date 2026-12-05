@echo off
setlocal
cd /d E:\Projects\Driver

echo === RouteOptimization DB setup ===
echo.

where docker >nul 2>&1
if errorlevel 1 (
  echo Docker not found.
  echo Install Docker Desktop, OR use setup-db-psql.cmd if you already have PostgreSQL.
  pause
  exit /b 1
)

echo Starting PostgreSQL with Docker...
docker compose -f docker-compose.db.yml up -d
if errorlevel 1 (
  echo Failed to start container.
  pause
  exit /b 1
)

echo.
echo Waiting for DB to become ready...
timeout /t 5 /nobreak >nul

echo.
echo ============================================
echo Database is up.
echo.
echo Connection URL (copy this and send it):
echo postgresql://RouteOptimization:RouteOptimization@localhost:5433/RouteOptimization
echo.
echo Host:     localhost
echo Port:     5433
echo Database: RouteOptimization
echo User:     RouteOptimization
echo Password: RouteOptimization
echo ============================================
echo.
pause
