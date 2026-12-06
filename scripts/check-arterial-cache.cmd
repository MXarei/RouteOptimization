@echo off
cd /d "%~dp0.."
set "PY=%CD%\apps\api\.venv\Scripts\python.exe"
set "GEO=apps\api\data\arterials\isfahan.geojson"
echo === cache file ===
if exist "%GEO%" (
  "%PY%" -c "import json;from pathlib import Path;p=Path(r'%GEO%');d=json.loads(p.read_text(encoding='utf-8'));print('exists',True);print('features',len(d.get('features',[])));print('bytes',p.stat().st_size);print('source',(d.get('properties') or {}).get('source'));cy,cx=32.6546,51.6680;near=sum(1 for f in d.get('features',[]) for c in f['geometry']['coordinates'] if abs(c[1]-cy)<0.03 and abs(c[0]-cx)<0.03);print('near_center_verts_approx',near)"
) else (
  echo MISSING %GEO%
)
echo.
echo === local snap center ===
pushd apps\api
"%PY%" -c "from app.services.arterial import clear_arterial_cache, snap_to_local_arterial; clear_arterial_cache(); print(snap_to_local_arterial(32.6546, 51.6680))"
popd
pause
