@echo off
cd /d "%~dp0.."
set "PY=%CD%\apps\api\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
echo Materializing isfahan.geojson from CDP browser log (offline, no VPN)...
"%PY%" scripts\materialize_isfahan_from_cdp_log.py
if errorlevel 1 (
  echo FAILED
  pause
  exit /b 1
)
echo.
echo Next: run scripts\finish-arterial-vpn-free.cmd  (will skip download if geojson OK)
pause
