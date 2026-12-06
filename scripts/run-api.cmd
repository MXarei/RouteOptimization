@echo off
setlocal
cd /d "%~dp0..\apps\api"
title RouteOptimization-API
echo === API http://127.0.0.1:8000 ===
echo Folder: %CD%
echo.
if not exist ".venv\Scripts\python.exe" (
  echo ERROR: missing .venv
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
echo.
echo API exited.
pause
endlocal
