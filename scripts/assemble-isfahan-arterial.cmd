@echo off
setlocal
cd /d "%~dp0.."
set OUT=apps\api\data\arterials\isfahan.geojson
set MONO=apps\api\data\arterials\isfahan.geojson.gz.b64
set ART=apps\api\data\arterials

if exist "%MONO%" goto decode
if exist "%ART%\isfahan.geojson.gz.b64.part01" goto concat_parts
if exist "%ART%\isfahan.geojson.gz.b64.ch00" goto decode

where py >nul 2>&1 && (py -3 scripts\materialize_isfahan_from_cdp_log.py 2>nul & if exist "%OUT%" goto done)
where python >nul 2>&1 && (python scripts\materialize_isfahan_from_cdp_log.py 2>nul & if exist "%OUT%" goto done)

echo Missing b64 payload under %ART%
echo Expected: isfahan.geojson.gz.b64 OR part01-03 OR ch00-ch52
exit /b 1

:concat_parts
py -3 -c "from pathlib import Path; r=Path('apps/api/data/arterials'); b=''.join(p.read_text(encoding='ascii').replace('__APPEND__','') for p in sorted(r.glob('isfahan.geojson.gz.b64.part0*'))); Path('apps/api/data/arterials/isfahan.geojson.gz.b64').write_text(b,encoding='ascii')" 2>nul
if errorlevel 1 python -c "from pathlib import Path; r=Path('apps/api/data/arterials'); b=''.join(p.read_text(encoding='ascii').replace('__APPEND__','') for p in sorted(r.glob('isfahan.geojson.gz.b64.part0*'))); Path('apps/api/data/arterials/isfahan.geojson.gz.b64').write_text(b,encoding='ascii')"

:decode
where py >nul 2>&1 && (py -3 scripts\decode_isfahan_gz_b64.py & goto done)
where python >nul 2>&1 && (python scripts\decode_isfahan_gz_b64.py & goto done)
echo Install Python 3 or add py/python to PATH.
exit /b 1

:done
if errorlevel 1 exit /b 1
echo Wrote %OUT%
exit /b 0