@echo off
cd /d "%~dp0.."
echo === pytest test_arterial_local ===
cd apps\api
python -m pytest tests/test_arterial_local.py -v
if errorlevel 1 (
  echo TESTS FAILED
  pause
  exit /b 1
)
cd ..\..
echo === commit Task 1 files only ===
git add apps/api/app/services/arterial.py apps/api/tests/test_arterial_local.py
git commit -m "feat(bus): snap stations to local arterial GeoJSON before Overpass"
git status -sb
echo DONE
pause
