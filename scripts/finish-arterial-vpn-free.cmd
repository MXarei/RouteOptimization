@echo off
setlocal
cd /d "%~dp0.."

if not exist "apps\api\.venv\Scripts\python.exe" (
  echo Creating apps\api\.venv ...
  pushd apps\api
  python -m venv .venv
  if errorlevel 1 (
    echo ERROR: python -m venv failed
    pause
    exit /b 1
  )
  popd
)

set "PY=%CD%\apps\api\.venv\Scripts\python.exe"
set "GEO=apps\api\data\arterials\isfahan.geojson"

echo === 0) Ensure deps ===
"%PY%" -m pip install -q -r "%CD%\apps\api\requirements.txt"
if errorlevel 1 goto :fail

echo === 1) Unit tests (local arterial) ===
pushd apps\api
"%PY%" -m pytest tests/test_arterial_local.py -v
if errorlevel 1 (
  popd
  goto :fail
)
popd

echo === 2) Arterial GeoJSON ===
if exist "%GEO%" (
  "%PY%" -c "import json;from pathlib import Path;p=Path(r'%GEO%');d=json.loads(p.read_text(encoding='utf-8'));print('existing features',len(d.get('features',[])),'bytes',p.stat().st_size);assert len(d.get('features',[]))>=50"
  if errorlevel 1 (
    echo Existing geojson invalid — rebuilding...
    goto :build
  )
  echo Using existing %GEO% — skip slow download.
  goto :smoke
)

:build
echo Building via OSM tiles (may take several minutes; progress every tile)...
"%PY%" "%CD%\scripts\build_arterials_isfahan.py"
if errorlevel 1 goto :fail

:smoke
echo === 3) Smoke snap at Isfahan center ===
pushd apps\api
"%PY%" -c "from app.services.arterial import clear_arterial_cache, snap_to_local_arterial; clear_arterial_cache(); p=snap_to_local_arterial(32.6546, 51.6680); print(p); assert p is not None, 'snap failed'"
if errorlevel 1 (
  popd
  goto :fail
)
popd

echo === 4) Bus optimize regression ===
pushd apps\api
"%PY%" -m pytest tests/test_arterial_local.py tests/test_bus_optimize.py -v
if errorlevel 1 (
  popd
  goto :fail
)
popd

echo === 5) Git commit ===
git add apps/api/app/services/arterial.py apps/api/tests/test_arterial_local.py apps/api/data/arterials/isfahan.geojson scripts/build_arterials_isfahan.py scripts/build-arterials-isfahan.cmd apps/api/.env.example README.md
git status -sb
git commit -m "feat(bus): VPN-free Isfahan arterial snap via local GeoJSON"
if errorlevel 1 (
  echo Commit failed or nothing new to commit — check status above.
)
git status -sb
echo ALL DONE
pause
exit /b 0

:fail
echo FAILED — see errors above.
pause
exit /b 1
