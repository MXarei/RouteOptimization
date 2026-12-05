@echo off
setlocal
cd /d E:\Projects\Driver\apps\api

echo === RouteOptimization API (:8000) ===
echo.

if not exist ".venv\Scripts\python.exe" (
  echo Creating venv...
  python -m venv .venv
  if errorlevel 1 (
    echo ERROR: python venv failed
    pause
    exit /b 1
  )
)

echo Installing packages...
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt

echo.
echo Freeing port 8000 if needed...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000" ^| findstr "LISTENING"') do (
  echo Killing PID %%a
  taskkill /F /PID %%a >nul 2>&1
)

echo.
echo Starting uvicorn on http://0.0.0.0:8000 ...
echo.
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
echo.
echo API stopped.
pause
