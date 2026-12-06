@echo off
cd /d "%~dp0.."
python scripts\build_arterials_isfahan.py
if errorlevel 1 (
  echo BUILD FAILED
  pause
  exit /b 1
)
pause
