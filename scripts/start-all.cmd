@echo off
setlocal EnableExtensions
cd /d "%~dp0.."

set "LOG=%CD%\start-all-log.txt"
echo === start-all %DATE% %TIME% === > "%LOG%"
echo Project: %CD%>> "%LOG%"
echo Project: %CD%

echo ============================================
echo   RouteOptimization - Auto Start
echo ============================================
echo.

echo [1/5] Python venv
if not exist "apps\api\.venv\Scripts\python.exe" (
  echo Creating venv... >> "%LOG%"
  pushd apps\api
  python -m venv .venv >> "%LOG%" 2>&1
  if errorlevel 1 goto :fail
  popd
) else (
  echo OK >> "%LOG%"
)

echo [2/5] pip install
"apps\api\.venv\Scripts\python.exe" -m pip install -q -r "apps\api\requirements.txt" >> "%LOG%" 2>&1
if errorlevel 1 goto :fail

echo [3/5] ensure_db
"apps\api\.venv\Scripts\python.exe" "scripts\ensure_db.py" > "ensure-db-log.txt" 2>&1
type "ensure-db-log.txt"
type "ensure-db-log.txt" >> "%LOG%"
REM ensure_db returning non-zero is non-fatal

echo [4/5] npm modules
if not exist "apps\web\node_modules" (
  pushd apps\web
  call npm install >> "%LOG%" 2>&1
  if errorlevel 1 (
    popd
    goto :fail
  )
  popd
)

echo [5/5] free ports + start API/Web
"apps\api\.venv\Scripts\python.exe" "scripts\free-ports.py" 5173 8000 3848 3847 >> "%LOG%" 2>&1

start "RouteOptimization-API" cmd /k call "%~dp0run-api.cmd"
timeout /t 2 /nobreak >nul
start "RouteOptimization-Web" cmd /k call "%~dp0run-web.cmd"

echo Waiting for API...
"apps\api\.venv\Scripts\python.exe" "scripts\wait-api-health.py" >> "%LOG%" 2>&1

timeout /t 2 /nobreak >nul
start "" "http://localhost:5173"

echo.
echo ============================================
echo API:  http://localhost:8000/health
echo Web:  http://localhost:5173
echo Log:  %LOG%
echo Keep API + Web windows open.
echo ============================================
echo.
echo Done. Press any key to close this launcher window.
pause
exit /b 0

:fail
echo.
echo ERROR — see %LOG%
echo. >> "%LOG%"
echo FAILED >> "%LOG%"
type "%LOG%"
echo.
pause
exit /b 1
