@echo off
cd /d "%~dp0.."
"%CD%\apps\api\.venv\Scripts\python.exe" scripts\analyze_arterial_geojson.py
pause
