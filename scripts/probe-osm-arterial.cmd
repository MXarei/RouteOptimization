@echo off
cd /d "%~dp0.."
set "PY=%CD%\apps\api\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
echo Probing OSM API (8s timeout)...
"%PY%" -c "import urllib.request; url='https://api.openstreetmap.org/api/0.6/map?bbox=51.66,32.65,51.67,32.66'; r=urllib.request.Request(url, headers={'User-Agent':'DriverProbe/1.0'});
import sys
try:
  with urllib.request.urlopen(r, timeout=8) as resp:
    data=resp.read(200)
    print('OSM OK', resp.status, 'bytes_sample', len(data))
except Exception as e:
  print('OSM FAIL', type(e).__name__, e)
  sys.exit(1)"
echo.
echo If OSM FAIL, tiling will hang — stop finish script with Ctrl+C.
pause
