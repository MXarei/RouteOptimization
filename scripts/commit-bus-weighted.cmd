@echo off
setlocal EnableExtensions
cd /d "%~dp0.."
set "LOG=%~dp0..\bus-weighted-test-log.txt"
set "PYTHONUNBUFFERED=1"

echo === Bus weighted accuracy tests ===
cd /d "%~dp0..\apps\api"
".venv\Scripts\python.exe" -m pytest tests\test_bus_optimize.py tests\test_bus_assign.py tests\test_bus_station.py -v --tb=short > "%LOG%" 2>&1
set PYEXIT=%ERRORLEVEL%
type "%LOG%"
if not "%PYEXIT%"=="0" (
  echo TESTS FAILED
  pause
  exit /b 1
)

cd /d "%~dp0.."
git add apps/api/app/models.py apps/api/app/domain/bus_assign.py apps/api/app/services/bus_optimize.py apps/api/app/services/osrm.py apps/api/tests/test_bus_assign.py apps/api/tests/test_bus_optimize.py README.md docs/superpowers/specs/2026-12-06-bus-weighted-accuracy-design.md scripts/commit-bus-weighted.cmd
git commit -m "feat(bus): weighted 2:1 joint station-bus assignment with OSRM distances"
if errorlevel 1 (
  echo COMMIT FAILED
  pause
  exit /b 1
)
git log -1 --oneline
echo SUCCESS
pause
endlocal
