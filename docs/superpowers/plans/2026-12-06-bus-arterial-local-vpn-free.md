# Bus Arterial Local (VPN-free) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Snap bus stations to Isfahan arterial roads from a local GeoJSON so Optimize works without VPN/Overpass.

**Architecture:** Ship `apps/api/data/arterials/isfahan.geojson`. `arterial.py` loads it once, projects points onto LineStrings within 900 m, then optionally tries Overpass, else returns `None` for OSRM fallback. A build script regenerates the GeoJSON when Overpass is reachable.

**Tech Stack:** Python 3.11, httpx, stdlib `json`/`pathlib`, pytest, existing `LatLng` / `_project_point_to_segment` helpers.

**Spec:** `docs/superpowers/specs/2026-12-06-bus-arterial-local-vpn-free-design.md`

## Global Constraints

- No VPN required for normal Optimize when `isfahan.geojson` is present.
- Highway classes: `trunk` / `primary` / `secondary` only.
- Search radius remains `SEARCH_RADIUS_M = 900`.
- No API/UI contract changes (`on_arterial`, `stations_on_arterial` unchanged).
- CI must not call live Overpass.
- Prefer Windows PowerShell from repo root `E:\Projects\Driver`.
- TDD: failing test first for snap/loader behavior.

## File map

| File | Responsibility |
|------|----------------|
| `apps/api/data/arterials/isfahan.geojson` | Committed arterial LineStrings for demo bbox |
| `apps/api/app/services/arterial.py` | Local GeoJSON load + snap; Overpass secondary; `None` tertiary |
| `apps/api/tests/test_arterial_local.py` | Unit tests for local snap / miss / env path |
| `scripts/build_arterials_isfahan.py` | Overpass → GeoJSON regenerator |
| `scripts/build-arterials-isfahan.cmd` | Windows launcher for the script |
| `apps/api/.env.example` | `ARTERIAL_GEOJSON` + note Overpass optional |
| `README.md` | Short note: local arterials, no VPN for Isfahan |

---

### Task 1: Local GeoJSON snap (TDD)

**Files:**
- Create: `apps/api/tests/test_arterial_local.py`
- Modify: `apps/api/app/services/arterial.py`
- Test: `apps/api/tests/test_arterial_local.py`

**Interfaces:**
- Consumes: existing `_project_point_to_segment`, `_hav_m`, `SEARCH_RADIUS_M`, `LatLng`
- Produces:
  - `def clear_arterial_cache() -> None`
  - `def load_arterial_segments(path: str | None = None) -> list[list[tuple[float, float]]]`
    - each segment = list of `(lat, lng)` vertices
  - `def snap_to_local_arterial(lat: float, lng: float, *, radius_m: float = SEARCH_RADIUS_M) -> LatLng | None`
  - `async def snap_to_arterial(...)` tries local first, then Overpass

- [ ] **Step 1: Write failing tests**

```python
"""Local arterial GeoJSON snap (no live Overpass)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import arterial as arterial_mod


@pytest.fixture(autouse=True)
def _clear_cache():
    arterial_mod.clear_arterial_cache()
    yield
    arterial_mod.clear_arterial_cache()


def test_snap_to_local_arterial_hits_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    geo = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"highway": "primary"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [
                        [51.6680, 32.6540],
                        [51.6700, 32.6540],
                    ],
                },
            }
        ],
    }
    path = tmp_path / "a.geojson"
    path.write_text(json.dumps(geo), encoding="utf-8")
    monkeypatch.setenv("ARTERIAL_GEOJSON", str(path))
    arterial_mod.clear_arterial_cache()

    pt = arterial_mod.snap_to_local_arterial(32.6545, 51.6690)
    assert pt is not None
    assert abs(pt.lat - 32.6540) < 1e-5
    assert abs(pt.lng - 51.6690) < 1e-4


def test_snap_to_local_arterial_outside_radius(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    geo = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"highway": "primary"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[51.6680, 32.6540], [51.6700, 32.6540]],
                },
            }
        ],
    }
    path = tmp_path / "a.geojson"
    path.write_text(json.dumps(geo), encoding="utf-8")
    monkeypatch.setenv("ARTERIAL_GEOJSON", str(path))
    arterial_mod.clear_arterial_cache()

    assert arterial_mod.snap_to_local_arterial(32.70, 51.70) is None


@pytest.mark.asyncio
async def test_snap_to_arterial_prefers_local(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    geo = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"highway": "trunk"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[51.66, 32.65], [51.67, 32.65]],
                },
            }
        ],
    }
    path = tmp_path / "a.geojson"
    path.write_text(json.dumps(geo), encoding="utf-8")
    monkeypatch.setenv("ARTERIAL_GEOJSON", str(path))
    arterial_mod.clear_arterial_cache()

    async def _boom(*_a, **_k):
        raise AssertionError("Overpass must not be called when local hits")

    monkeypatch.setattr(arterial_mod, "_snap_overpass", _boom)
    pt = await arterial_mod.snap_to_arterial(32.6501, 51.665)
    assert pt is not None
```

- [ ] **Step 2: Run tests — expect FAIL**

```powershell
cd E:\Projects\Driver\apps\api
python -m pytest tests/test_arterial_local.py -v
```

Expected: FAIL (`clear_arterial_cache` / `snap_to_local_arterial` missing).

- [ ] **Step 3: Implement local load + snap in `arterial.py`**

Add (keep existing Overpass helpers; rename body of current `snap_to_arterial` Overpass loop into `_snap_overpass`):

```python
from pathlib import Path

_segments_cache: list[list[tuple[float, float]]] | None = None
_segments_path_used: str | None = None

def _default_arterial_path() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "arterials" / "isfahan.geojson"

def clear_arterial_cache() -> None:
    global _segments_cache, _segments_path_used
    _segments_cache = None
    _segments_path_used = None

def _resolve_arterial_path(path: str | None = None) -> Path:
    raw = (path or os.getenv("ARTERIAL_GEOJSON") or "").strip()
    if raw:
        return Path(raw)
    return _default_arterial_path()

def load_arterial_segments(path: str | None = None) -> list[list[tuple[float, float]]]:
    """Load LineString/MultiLineString coords as list of (lat,lng) polylines. Cached per path."""
    global _segments_cache, _segments_path_used
    resolved = str(_resolve_arterial_path(path).resolve()) if True else ""
    p = _resolve_arterial_path(path)
    key = str(p.resolve()) if p.exists() else str(p)
    if _segments_cache is not None and _segments_path_used == key:
        return _segments_cache
    segs: list[list[tuple[float, float]]] = []
    if not p.is_file():
        _segments_cache = segs
        _segments_path_used = key
        return segs
    data = json.loads(p.read_text(encoding="utf-8"))
    features = data.get("features") or []
    for feat in features:
        geom = (feat or {}).get("geometry") or {}
        gtype = geom.get("type")
        coords = geom.get("coordinates") or []
        if gtype == "LineString":
            segs.append([(float(c[1]), float(c[0])) for c in coords])
        elif gtype == "MultiLineString":
            for line in coords:
                segs.append([(float(c[1]), float(c[0])) for c in line])
    _segments_cache = segs
    _segments_path_used = key
    return segs

def snap_to_local_arterial(
    lat: float,
    lng: float,
    *,
    radius_m: float = SEARCH_RADIUS_M,
    path: str | None = None,
) -> LatLng | None:
    best: LatLng | None = None
    best_d = float("inf")
    for coords in load_arterial_segments(path):
        for i in range(len(coords) - 1):
            a_lat, a_lng = coords[i]
            b_lat, b_lng = coords[i + 1]
            proj = _project_point_to_segment(lat, lng, a_lat, a_lng, b_lat, b_lng)
            d = _hav_m(lat, lng, proj.lat, proj.lng)
            if d < best_d:
                best_d = d
                best = proj
    if best is None or best_d > radius_m:
        return None
    return best

async def _snap_overpass(...):  # move existing Overpass loop here; return LatLng | None

async def snap_to_arterial(...):
    local = snap_to_local_arterial(lat, lng, radius_m=radius_m)
    if local is not None:
        return local
    return await _snap_overpass(lat, lng, radius_m=radius_m, timeout_sec=timeout_sec)
```

Also `import json` at top. Fix the silly `if True` in the sketch — use clean resolve logic only.

Update Overpass warning text: remove “Try VPN” as the primary advice; say local file / `ARTERIAL_GEOJSON` instead.

- [ ] **Step 4: Run tests — expect PASS**

```powershell
cd E:\Projects\Driver\apps\api
python -m pytest tests/test_arterial_local.py -v
```

Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```powershell
git add apps/api/app/services/arterial.py apps/api/tests/test_arterial_local.py
git commit -m "feat(bus): snap stations to local arterial GeoJSON before Overpass"
```

---

### Task 2: Build script + committed Isfahan GeoJSON

**Files:**
- Create: `scripts/build_arterials_isfahan.py`
- Create: `scripts/build-arterials-isfahan.cmd`
- Create: `apps/api/data/arterials/isfahan.geojson`
- Create: `apps/api/data/arterials/.gitkeep` (optional if geojson present)

**Interfaces:**
- Consumes: Overpass mirrors (same as arterial) when regenerating
- Produces: FeatureCollection of LineString features with `properties.highway`

Bbox (fixed): `south=32.30`, `west=51.30`, `north=32.90`, `east=51.85`.

- [ ] **Step 1: Write `scripts/build_arterials_isfahan.py`**

```python
"""Fetch Isfahan arterial ways from Overpass → apps/api/data/arterials/isfahan.geojson.

Run when Overpass is reachable (does not need to run for end users).
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "apps" / "api" / "data" / "arterials" / "isfahan.geojson"
MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.openstreetmap.ru/cgi/interpreter",
]
SOUTH, WEST, NORTH, EAST = 32.30, 51.30, 32.90, 51.85

QUERY = f"""
[out:json][timeout:180];
(
  way["highway"="trunk"]({SOUTH},{WEST},{NORTH},{EAST});
  way["highway"="primary"]({SOUTH},{WEST},{NORTH},{EAST});
  way["highway"="secondary"]({SOUTH},{WEST},{NORTH},{EAST});
);
out geom;
"""


def fetch() -> dict:
    data = urllib.parse.urlencode({"data": QUERY}).encode()
    last_err: Exception | None = None
    for url in MIRRORS:
        try:
            req = urllib.request.Request(url, data=data, method="POST")
            with urllib.request.urlopen(req, timeout=200) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            print(f"mirror failed {url}: {exc}", file=sys.stderr)
    raise SystemExit(f"All Overpass mirrors failed: {last_err}")


def to_geojson(payload: dict) -> dict:
    features = []
    for el in payload.get("elements") or []:
        if el.get("type") != "way":
            continue
        geom = el.get("geometry") or []
        if len(geom) < 2:
            continue
        hw = (el.get("tags") or {}).get("highway", "")
        coords = [[float(p["lon"]), float(p["lat"])] for p in geom]
        features.append(
            {
                "type": "Feature",
                "properties": {"highway": hw, "osm_id": el.get("id")},
                "geometry": {"type": "LineString", "coordinates": coords},
            }
        )
    return {
        "type": "FeatureCollection",
        "properties": {
            "bbox": [WEST, SOUTH, EAST, NORTH],
            "highways": ["trunk", "primary", "secondary"],
        },
        "features": features,
    }


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    gj = to_geojson(fetch())
    OUT.write_text(json.dumps(gj, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {len(gj['features'])} features → {OUT}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Write `scripts/build-arterials-isfahan.cmd`**

```bat
@echo off
cd /d "%~dp0.."
python scripts\build_arterials_isfahan.py
if errorlevel 1 pause
```

- [ ] **Step 3: Generate or obtain `isfahan.geojson`**

Try:

```powershell
cd E:\Projects\Driver
python scripts\build_arterials_isfahan.py
```

- If Overpass succeeds: keep the written file (expect hundreds+ features).
- If all mirrors fail (typical without VPN): use an alternate reachable OSM source on the agent machine, or fetch via a temporary tunnel **only for this one-time generate step**, then commit the file. Do **not** leave Optimize depending on live Overpass.
- Sanity check:

```powershell
python -c "import json;from pathlib import Path;p=Path('apps/api/data/arterials/isfahan.geojson');d=json.loads(p.read_text(encoding='utf-8'));print(len(d['features']), p.stat().st_size)"
```

Expected: `features >= 50`, file size clearly non-trivial (typically >100 KB).

- [ ] **Step 4: Smoke local snap on Isfahan center**

```powershell
cd E:\Projects\Driver\apps\api
python -c "from app.services.arterial import clear_arterial_cache, snap_to_local_arterial; clear_arterial_cache(); p=snap_to_local_arterial(32.6546, 51.6680); print(p)"
```

Expected: a `LatLng` near the center (not `None`).

- [ ] **Step 5: Commit**

```powershell
git add scripts/build_arterials_isfahan.py scripts/build-arterials-isfahan.cmd apps/api/data/arterials/isfahan.geojson
git commit -m "data(bus): add Isfahan arterial GeoJSON and build script"
```

---

### Task 3: Docs + regression

**Files:**
- Modify: `apps/api/.env.example`
- Modify: `README.md` (bus section ~line 20 and env table)
- Test: `apps/api/tests/test_arterial_local.py` + existing `tests/test_bus_optimize.py`

- [ ] **Step 1: Update `.env.example`**

Replace Overpass-only comment with:

```env
# Local arterial GeoJSON (default: data/arterials/isfahan.geojson). No VPN needed.
# ARTERIAL_GEOJSON=E:/Projects/Driver/apps/api/data/arterials/isfahan.geojson

# Optional Overpass mirror (only if regenerating arterials or enriching outside coverage)
# OVERPASS_URL=https://overpass.kumi.systems/api/interpreter
```

- [ ] **Step 2: Update README bus bullets**

Change the شریانی bullet to say stations snap to **local OSM arterial GeoJSON (Isfahan)** first; Overpass optional; OSRM nearest fallback. Add `ARTERIAL_GEOJSON` to the env table.

- [ ] **Step 3: Run focused tests**

```powershell
cd E:\Projects\Driver\apps\api
python -m pytest tests/test_arterial_local.py tests/test_bus_optimize.py -v --timeout=120
```

Expected: PASS (skip or avoid full taxi suite if it hangs).

- [ ] **Step 4: Commit**

```powershell
git add apps/api/.env.example README.md
git commit -m "docs: document VPN-free local arterial snap for Isfahan bus"
```

---

## Spec coverage checklist

| Spec item | Task |
|-----------|------|
| Local `isfahan.geojson` | Task 2 |
| Load once + snap within 900 m | Task 1 |
| Overpass secondary / OSRM tertiary | Task 1 (+ existing `bus_optimize`) |
| `ARTERIAL_GEOJSON` | Task 1 + 3 |
| Build script | Task 2 |
| Tests without live Overpass | Task 1 |
| README / `.env.example` | Task 3 |
| No API/UI contract change | All tasks |

## Placeholder / consistency review

- Names locked: `clear_arterial_cache`, `load_arterial_segments`, `snap_to_local_arterial`, `_snap_overpass`, `snap_to_arterial`.
- GeoJSON coords always `[lng, lat]`; internal segments always `(lat, lng)`.
- No TBD steps remaining.
