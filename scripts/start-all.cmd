@echo off
setlocal EnableExtensions
cd /d E:\Projects\Driver

title RouteOptimization Launcher
echo ============================================
echo   RouteOptimization - Auto Start
echo ============================================
echo.

REM --- Python venv ---
if not exist "apps\api\.venv\Scripts\python.exe" (
  echo [1/5] Creating Python venv...
  pushd apps\api
  python -m venv .venv
  if errorlevel 1 (
    echo ERROR: python/venv failed.
    pause
    exit /b 1
  )
  popd
) else (
  echo [1/5] Python venv OK
)

echo [2/5] Installing/updating API packages...
"apps\api\.venv\Scripts\python.exe" -m pip install -q -r "apps\api\requirements.txt"
if errorlevel 1 (
  echo ERROR: pip install failed.
  pause
  exit /b 1
)

REM --- Apply DB schema (safe to re-run) ---
echo [3/5] Applying DB schema RouteOptimization...
"apps\api\.venv\Scripts\python.exe" "scripts\apply_schema.py"
if errorlevel 1 (
  echo WARNING: schema apply failed. Check PostgreSQL / .env
  echo Continuing startup anyway...
)

REM --- Node modules ---
if not exist "apps\web\node_modules" (
  echo [4/5] npm install...
  pushd apps\web
  call npm install
  if errorlevel 1 (
    echo ERROR: npm install failed.
    popd
    pause
    exit /b 1
  )
  popd
) else (
  echo [4/5] node_modules OK
)

echo [5/5] Starting API :8000 and Web :5173 ...
echo.

REM Free leftover ports (old + new)
for %%P in (5173 8000 3848 3847) do (
  for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":%%P" ^| findstr "LISTENING"') do (
    echo Killing PID %%a on %%P
    taskkill /F /PID %%a >nul 2>&1
  )
)
timeout /t 2 /nobreak >nul

REM Bind to 127.0.0.1 to avoid some Windows permission issues with 0.0.0.0
start "RouteOptimization-API" cmd /k "cd /d E:\Projects\Driver\apps\api && .venv\Scripts\activate.bat && python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload"

echo Waiting for API on :8000 ...
set API_OK=0
for /l %%i in (1,1,25) do (
  timeout /t 1 /nobreak >nul
  powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/health -TimeoutSec 1; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }"
  if not errorlevel 1 (
    set API_OK=1
    goto api_ready
  )
)

:api_ready
if "%API_OK%"=="1" (
  echo API is UP: http://localhost:8000/health
) else (
  echo.
  echo ERROR: API did not start on port 8000.
  echo Look at the "RouteOptimization-API" window for the real error.
  echo Or run:  scripts\start-api.cmd
  echo.
  pause
)

start "RouteOptimization-Web" cmd /k "cd /d E:\Projects\Driver\apps\web && npm run dev"

timeout /t 3 /nobreak >nul
start "" http://localhost:5173

echo.
echo ============================================
echo API:  http://localhost:8000/health
echo Web:  http://localhost:5173
echo Keep BOTH windows open (API + Web).
echo ============================================
echo.
pause
