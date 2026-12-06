@echo off
setlocal EnableExtensions
cd /d "%~dp0.."

set "LOG=%~dp0..\bus-harden-test-log.txt"
set "PYTHONUNBUFFERED=1"

echo === Bus harden tests (required) ===
cd /d "%~dp0..\apps\api"
if not exist ".venv\Scripts\python.exe" (
  echo ERROR: apps\api\.venv not found.
  pause
  exit /b 1
)

".venv\Scripts\python.exe" -m pytest tests\test_bus_optimize.py tests\test_bus_assign.py tests\test_bus_station.py -v --tb=short > "%LOG%" 2>&1
set PYEXIT=%ERRORLEVEL%
type "%LOG%"
if not "%PYEXIT%"=="0" (
  echo.
  echo BUS TESTS FAILED — no commit.
  pause
  exit /b 1
)

cd /d "%~dp0.."
echo.
echo === Git commit ===
git add apps/api/app/domain/bus_cluster.py apps/api/app/domain/bus_assign.py apps/api/app/domain/geometry.py apps/api/app/services/osrm.py apps/api/app/services/bus_optimize.py apps/api/app/models.py apps/api/tests/test_bus_optimize.py apps/api/tests/test_bus_assign.py apps/api/tests/test_bus_station.py apps/api/tests/conftest.py apps/web/src/types.ts README.md docs/superpowers/specs/2026-12-06-bus-optimize-hardening-design.md docs/superpowers/plans/2026-12-06-bus-optimize-hardening.md scripts/verify-and-commit-bus-hardening.cmd

git status --short
git commit -m "feat(bus): harden clustering, on-road stations, and metrics"
if errorlevel 1 (
  echo COMMIT FAILED — maybe nothing new to commit, or git user.name missing.
  pause
  exit /b 1
)

echo.
git log -1 --oneline
echo.
echo SUCCESS — bus tests green and commit created.
pause
endlocal
