@echo off
cd /d "%~dp0.."
set "PY=%CD%\apps\api\.venv\Scripts\python.exe"
pushd apps\api
"%PY%" -c "
from pathlib import Path
from app.services.arterial import (
  clear_arterial_cache, load_arterial_segments, snap_to_local_arterial,
  _default_arterial_path, _hav_m, SEARCH_RADIUS_M,
)
clear_arterial_cache()
p = _default_arterial_path()
print('path', p, 'exists', p.is_file(), 'size', p.stat().st_size if p.is_file() else 0)
segs = load_arterial_segments()
print('segments', len(segs), 'verts', sum(len(s) for s in segs))
lat, lng = 32.6546, 51.6680
best_d = 1e18
for coords in segs:
  for a_lat, a_lng in coords:
    d = _hav_m(lat, lng, a_lat, a_lng)
    if d < best_d:
      best_d = d
print('nearest_vertex_m', round(best_d,1), 'radius', SEARCH_RADIUS_M)
print('snap', snap_to_local_arterial(lat, lng))
print('snap_5km', snap_to_local_arterial(lat, lng, radius_m=5000))
"
popd
pause
