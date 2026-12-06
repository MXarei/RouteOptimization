@echo off
cd /d "%~dp0.."
set "PY=%CD%\apps\api\.venv\Scripts\python.exe"
echo Turn VPN ON first, then press any key...
pause >nul
echo Testing Overpass snap near Isfahan center...
pushd apps\api
"%PY%" -c "import asyncio; from app.services.arterial import snap_to_arterial; p=asyncio.run(snap_to_arterial(32.6546, 51.6680)); print('RESULT', p); assert p is not None, 'Overpass failed — check VPN / OVERPASS_URL'"
if errorlevel 1 (
  echo FAILED
  popd
  pause
  exit /b 1
)
popd
echo OK — Overpass works. Restart API and run Optimize.
pause
