@echo off
setlocal
cd /d "%~dp0.."

echo ============================================================
echo  ONE-TIME arterial cache (VPN required for this step only)
echo  After success, Optimize works WITHOUT VPN.
echo ============================================================
echo.
echo 1) Turn VPN ON
echo 2) Press any key to download Isfahan trunk/primary/secondary roads
pause >nul

if not exist "apps\api\.venv\Scripts\python.exe" (
  echo Creating venv...
  pushd apps\api
  python -m venv .venv
  if errorlevel 1 (
    echo ERROR: venv failed
    pause
    exit /b 1
  )
  popd
)

set "PY=%CD%\apps\api\.venv\Scripts\python.exe"
"%PY%" -m pip install -q -r "%CD%\apps\api\requirements.txt"

echo.
echo Downloading via Overpass (9 smaller tiles; may take several minutes)...
echo If some tiles 502, script keeps good tiles and retries others.
"%PY%" "%CD%\scripts\build_arterials_isfahan.py"
if errorlevel 1 (
  echo.
  echo FAILED — wait 1-2 min, keep VPN ON, run this script again.
  echo Or set OVERPASS_URL in apps\api\.env to https://lz4.overpass-api.de/api/interpreter
  pause
  exit /b 1
)

echo.
echo Smoke snap at Isfahan center (local file only, no network)...
pushd apps\api
"%PY%" -c "from app.services.arterial import clear_arterial_cache, snap_to_local_arterial; clear_arterial_cache(); p=snap_to_local_arterial(32.6546, 51.6680); print('SNAP', p); assert p is not None, 'cache incomplete — center not covered'"
if errorlevel 1 (
  popd
  echo FAILED smoke
  pause
  exit /b 1
)
popd

echo.
echo OK — cache ready at apps\api\data\arterials\isfahan.geojson
echo You can turn VPN OFF. Restart API, then Optimize.
pause
exit /b 0
