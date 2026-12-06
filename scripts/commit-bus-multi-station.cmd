@echo off
setlocal
cd /d "%~dp0.."
set "LOG=%CD%\bus-multi-test-log.txt"
set "PYTHONUNBUFFERED=1"
cd apps\api
".venv\Scripts\python.exe" -m pytest tests\test_bus_optimize.py tests\test_bus_assign.py tests\test_bus_station.py -v --tb=short > "%LOG%" 2>&1
set PYEXIT=%ERRORLEVEL%
type "%LOG%"
if not "%PYEXIT%"=="0" (
  echo TESTS FAILED
  pause
  exit /b 1
)
cd /d "%~dp0.."
echo SUCCESS tests. Commit manually if desired.
pause
endlocal
