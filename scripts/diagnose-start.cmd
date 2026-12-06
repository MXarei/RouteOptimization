@echo off
setlocal EnableExtensions
cd /d "%~dp0.."
set "LOG=%~dp0..\start-diagnose-log.txt"

echo Writing log to %LOG%
echo === diagnose %DATE% %TIME% === > "%LOG%"

echo. >> "%LOG%"
echo --- python --- >> "%LOG%"
where python >> "%LOG%" 2>&1
"apps\api\.venv\Scripts\python.exe" --version >> "%LOG%" 2>&1
if errorlevel 1 (
  echo NO VENV PYTHON >> "%LOG%"
)

echo. >> "%LOG%"
echo --- .env --- >> "%LOG%"
if exist "apps\api\.env" (
  type "apps\api\.env" >> "%LOG%"
) else (
  echo MISSING apps\api\.env >> "%LOG%"
)

echo. >> "%LOG%"
echo --- ensure_db.py --- >> "%LOG%"
"apps\api\.venv\Scripts\python.exe" "scripts\ensure_db.py" >> "%LOG%" 2>&1
echo ensure_db exit=%ERRORLEVEL% >> "%LOG%"

echo. >> "%LOG%"
echo --- ports --- >> "%LOG%"
netstat -ano | findstr ":8000 :5173" >> "%LOG%" 2>&1

echo.
echo Done. Open start-diagnose-log.txt
type "%LOG%"
pause
endlocal
