@echo off
cd /d E:\Projects\Driver\apps\api
echo Testing DB connection from .env ...
if exist .venv\Scripts\python.exe (
  .venv\Scripts\python.exe -c "import asyncio; from app.db import ping_db, get_database_url; print('URL host:', get_database_url().split('@')[-1]); print('ping:', asyncio.run(ping_db()))"
) else (
  python -c "import asyncio; from app.db import ping_db, get_database_url; print('URL host:', get_database_url().split('@')[-1]); print('ping:', asyncio.run(ping_db()))"
)
pause
