# Bus Plan Stable Stations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bus routes start at the first main-street station (up to 5 per bus), persist that plan, and never shuffle station coordinates on later Optimizes except rare add/remove under hard lock rules.

**Architecture:** First solve clusters passengers, seeds up to 5 stations per bus, landmark-snaps them onto allowed urban highways, orders toward destination, and stores the plan in the request/scenario. Later solves reuse locked coordinates: reassign passengers by nearest station with spare seats, add a station only if walk > 700 m and the bus has < 5 stations, remove a station only if empty and nobody is within 600 m. OSRM `/nearest` is never used to place stations.

**Tech Stack:** Python 3.11, FastAPI, Pydantic, pytest, existing `arterial.py` / `bus_stations.py` / `bus_optimize.py`, React + TypeScript UI.

**Spec:** `docs/superpowers/specs/2026-12-06-bus-plan-stable-stations-design.md`

## Global Constraints

- Max **5** stations per bus (`BUS_MAX_STATIONS = 5`); filling is not required.
- Route shape: `S1 → S2 → … → S≤5 → destination`. No `kind=driver` stop.
- Station lock is **hard**: coordinates do not move unless `reset_stations=true`.
- New station only if distance to nearest existing station **> 700 m** and that bus has **< 5** stations.
- Remove station only if empty **and** no passenger within **600 m**.
- Allowed highways: `primary` / `secondary` / `tertiary`; `trunk` only with a nearby roundabout / four-way / traffic signal.
- Forbidden: `residential`, alleys, `service`, `motorway`, `motorway_link`.
- Landmark preference: roundabout > four-way > traffic_signal > named_place > mid-block arterial.
- OSRM `/nearest` must not place stations; OSRM `/route` is for geometry only.
- Ordinary Optimize is not a reset; UI «بازنشانی ایستگاه‌ها» sets `reset_stations=true`.
- CI tests must not call live Overpass/OSM; monkeypatch network helpers.
- Prefer Windows from `E:\Projects\Driver\apps\api` with `.venv\Scripts\python.exe -m pytest …`.
- Do not commit secrets. Commit after each task.

## File map

| File | Responsibility |
|------|----------------|
| `apps/api/app/models.py` | `BUS_MAX_STATIONS`, lock thresholds, `BusStation` landmark fields, `BusOptimizeRequest.reset_stations` + `stations` |
| `apps/api/app/services/arterial.py` | Landmark-aware snap; reject alley/motorway; `trunk` only with landmark |
| `apps/api/app/domain/bus_plan.py` | Later-solve: assign / add / remove against locked stations |
| `apps/api/app/services/bus_optimize.py` | First vs later pipeline; routes without bus-home start |
| `apps/api/app/domain/bus_stations.py` | Existing seeds + order (reuse) |
| `apps/api/tests/test_landmark_snap.py` | Offline landmark / highway tests |
| `apps/api/tests/test_bus_plan.py` | Lock / add / remove / cap tests |
| `apps/api/tests/test_bus_optimize.py` | First-solve route shape + no OSRM alley |
| `apps/web/src/types.ts` | Mirror new station/request fields |
| `apps/web/src/api.ts` | Send `stations` + `reset_stations` |
| `apps/web/src/App.tsx` | Optimize again vs reset button |
| `README.md` | One-paragraph bus plan behavior |

---

### Task 1: Contract — constants, station fields, request lock flags

**Files:**
- Modify: `apps/api/app/models.py`
- Modify: `apps/api/app/domain/bus_stations.py` (only if `BUS_MAX_STATIONS` import already exists — it does)
- Test: `apps/api/tests/test_bus_optimize.py` (request parsing via TestClient) **or** add `apps/api/tests/test_bus_models.py`
- Test: Create `apps/api/tests/test_bus_models.py`

**Interfaces:**
- Consumes: existing `BusOptimizeRequest`, `BusStation`
- Produces:
  - `BUS_MAX_STATIONS: int = 5`
  - `BUS_NEW_STATION_MIN_M: float = 700.0`
  - `BUS_EMPTY_STATION_KEEP_M: float = 600.0`
  - `BUS_LANDMARK_NEAR_M: float = 400.0`
  - `LandmarkKind = Literal["roundabout", "four_way", "traffic_signal", "named_place", "arterial", "none"]`
  - `BusStation.on_arterial: bool = False`
  - `BusStation.landmark_kind: LandmarkKind = "none"`
  - `BusOptimizeRequest.reset_stations: bool = False`
  - `BusOptimizeRequest.stations: list[BusStation] = Field(default_factory=list)`
  - `BusOptimizeMetrics.stations_locked: bool = False`

- [ ] **Step 1: Write the failing test**

Create `apps/api/tests/test_bus_models.py`:

```python
"""Bus plan request/station contract."""

from app.models import (
    BUS_EMPTY_STATION_KEEP_M,
    BUS_MAX_STATIONS,
    BUS_NEW_STATION_MIN_M,
    BusOptimizeRequest,
    BusStation,
    LatLng,
    NamedPoint,
)


def test_bus_plan_constants():
    assert BUS_MAX_STATIONS == 5
    assert BUS_NEW_STATION_MIN_M == 700.0
    assert BUS_EMPTY_STATION_KEEP_M == 600.0


def test_optimize_request_defaults_unlocked_empty_plan():
    req = BusOptimizeRequest(
        buses=[NamedPoint(id="b1", lat=32.65, lng=51.67)],
        passengers=[NamedPoint(id="p1", lat=32.66, lng=51.68)],
        destination=LatLng(lat=33.05, lng=51.50),
    )
    assert req.reset_stations is False
    assert req.stations == []


def test_optimize_request_accepts_locked_stations():
    st = BusStation(
        id="s1",
        lat=32.7023,
        lng=51.6491,
        passenger_ids=["p1"],
        bus_id="b1",
        on_arterial=True,
        landmark_kind="four_way",
    )
    req = BusOptimizeRequest(
        buses=[NamedPoint(id="b1", lat=32.65, lng=51.67)],
        passengers=[NamedPoint(id="p1", lat=32.66, lng=51.68)],
        destination=LatLng(lat=33.05, lng=51.50),
        stations=[st],
        reset_stations=False,
    )
    assert req.stations[0].landmark_kind == "four_way"
    assert req.stations[0].on_arterial is True
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bat
cd /d E:\Projects\Driver\apps\api
.venv\Scripts\python.exe -m pytest tests\test_bus_models.py -v
```

Expected: FAIL (`BUS_MAX_STATIONS` / `reset_stations` missing). `bus_stations.py` already imports `BUS_MAX_STATIONS` from `models` — defining it here also unblocks that module.

- [ ] **Step 3: Write minimal implementation**

In `apps/api/app/models.py` next to `BUS_CAPACITY`:

```python
BUS_CAPACITY = 44
BUS_MAX_STATIONS = 5
BUS_NEW_STATION_MIN_M = 700.0
BUS_EMPTY_STATION_KEEP_M = 600.0
BUS_LANDMARK_NEAR_M = 400.0
BUS_WEIGHT_ACCESS = 2.0
BUS_WEIGHT_BUS = 1.0

LandmarkKind = Literal[
    "roundabout",
    "four_way",
    "traffic_signal",
    "named_place",
    "arterial",
    "none",
]
```

Update `BusOptimizeRequest`:

```python
class BusOptimizeRequest(BaseModel):
    """اتوبوس‌ها + مسافران. ظرفیت ۴۴؛ ایستگاه‌ها قفل‌شدنی."""

    buses: list[NamedPoint]
    passengers: list[NamedPoint]
    destination: LatLng
    stations: list[BusStation] = Field(default_factory=list)
    reset_stations: bool = False
```

Pydantic forward-ref: `BusStation` is defined **after** `BusOptimizeRequest` today. Either move `BusStation` above the request, or keep request after `BusStation`. **Move `BusStation` (with new fields) above `BusOptimizeRequest`.**

```python
class BusStation(BaseModel):
    id: str
    lat: float
    lng: float
    passenger_ids: list[str]
    bus_id: str | None = None
    on_arterial: bool = False
    landmark_kind: LandmarkKind = "none"
```

Add on `BusOptimizeMetrics`:

```python
stations_snapped: bool = False
stations_locked: bool = False
```

- [ ] **Step 4: Run the tests and make sure they pass**

```bat
.venv\Scripts\python.exe -m pytest tests\test_bus_models.py -v
```

Expected: PASS. Also run `tests\test_bus_optimize.py` to confirm request still parses (extra fields default).

- [ ] **Step 5: Commit**

```bat
git add apps/api/app/models.py apps/api/tests/test_bus_models.py
git commit -m "feat(bus): add locked-plan request fields and station landmark metadata"
```

---

### Task 2: Landmark snap (main street, not alley/motorway)

**Files:**
- Create: `apps/api/tests/test_landmark_snap.py`
- Modify: `apps/api/app/services/arterial.py`
- Test: `apps/api/tests/test_landmark_snap.py`

**Interfaces:**
- Consumes: `_project_point_to_segment`, `_hav_m`, `SEARCH_RADIUS_M`, `ARTERIAL_HIGHWAYS`, `LatLng`, `BUS_LANDMARK_NEAR_M`
- Produces:
  - `STATION_HIGHWAYS = frozenset({"primary", "secondary", "tertiary"})`
  - `TRUNK_WITH_LANDMARK = "trunk"`
  - `FORBIDDEN_STATION_HIGHWAYS = frozenset({"motorway", "motorway_link", "residential", "living_street", "service", "footway", "path"})`
  - `LANDMARK_RANK = {"roundabout": 0, "four_way": 1, "traffic_signal": 2, "named_place": 3, "arterial": 4}`
  - `def snap_to_landmark_geometry(lat: float, lng: float, *, ways: list[dict], landmarks: list[dict], radius_m: float = SEARCH_RADIUS_M, landmark_near_m: float = 400.0) -> tuple[LatLng, str, str] | None`
    - each `way`: `{"highway": str, "coords": list[tuple[float, float]]}` with coords as `(lat, lng)`
    - each landmark: `{"kind": str, "lat": float, "lng": float}`
    - return `(point, landmark_kind, highway)` or `None`
  - `async def snap_to_landmark(lat, lng, *, radius_m=SEARCH_RADIUS_M) -> tuple[LatLng, str] | None`
    - uses local arterial segments as ways (highway unknown → treat as allowed arterial class `primary` unless properties exist)
    - then OSM API features; **never** calls `osrm.snap_to_road`

Keep `snap_to_arterial` for compatibility but `bus_optimize` will call `snap_to_landmark` after this task.

- [ ] **Step 1: Write the failing tests**

```python
"""Landmark snap: main street + junction preference; no alley/motorway."""

from app.services.arterial import snap_to_landmark_geometry


def _sec_ew():
    return {
        "highway": "secondary",
        "coords": [(32.7022, 51.6400), (32.7022, 51.6500), (32.7022, 51.6600)],
    }


def _res_alley():
    return {
        "highway": "residential",
        "coords": [(32.7010, 51.6490), (32.7030, 51.6490)],
    }


def test_prefers_four_way_on_secondary_over_residential_nearest():
    pt = snap_to_landmark_geometry(
        32.7015,
        51.6490,
        ways=[_res_alley(), _sec_ew()],
        landmarks=[{"kind": "four_way", "lat": 32.7022, "lng": 51.6491}],
        radius_m=1500,
        landmark_near_m=400,
    )
    assert pt is not None
    loc, kind, hw = pt
    assert kind == "four_way"
    assert hw == "secondary"
    assert abs(loc.lat - 32.7022) < 1e-4
    assert abs(loc.lng - 51.6491) < 1e-3


def test_rejects_residential_and_motorway_without_allowed_way():
    motor = {
        "highway": "motorway",
        "coords": [(32.70, 51.64), (32.70, 51.66)],
    }
    assert (
        snap_to_landmark_geometry(
            32.701,
            51.65,
            ways=[_res_alley(), motor],
            landmarks=[],
            radius_m=1500,
        )
        is None
    )


def test_trunk_rejected_without_landmark():
    trunk = {
        "highway": "trunk",
        "coords": [(32.7022, 51.64), (32.7022, 51.66)],
    }
    assert (
        snap_to_landmark_geometry(
            32.7023,
            51.65,
            ways=[trunk],
            landmarks=[],
            radius_m=1500,
            landmark_near_m=400,
        )
        is None
    )


def test_trunk_ok_with_roundabout():
    trunk = {
        "highway": "trunk",
        "coords": [(32.7022, 51.64), (32.7022, 51.66)],
    }
    pt = snap_to_landmark_geometry(
        32.7023,
        51.65,
        ways=[trunk],
        landmarks=[{"kind": "roundabout", "lat": 32.7022, "lng": 51.6500}],
        radius_m=1500,
        landmark_near_m=400,
    )
    assert pt is not None
    assert pt[1] == "roundabout"
    assert pt[2] == "trunk"


def test_midblock_arterial_when_no_landmark():
    pt = snap_to_landmark_geometry(
        32.7025,
        51.6500,
        ways=[_sec_ew()],
        landmarks=[],
        radius_m=1500,
        landmark_near_m=400,
    )
    assert pt is not None
    assert pt[1] == "arterial"
    assert pt[2] == "secondary"
```

- [ ] **Step 2: Run test to verify it fails**

```bat
.venv\Scripts\python.exe -m pytest tests\test_landmark_snap.py -v
```

Expected: FAIL (`snap_to_landmark_geometry` missing).

- [ ] **Step 3: Write minimal implementation**

Add to `apps/api/app/services/arterial.py`:

```python
from app.models import BUS_LANDMARK_NEAR_M, LatLng

STATION_HIGHWAYS = frozenset({"primary", "secondary", "tertiary"})
FORBIDDEN_STATION_HIGHWAYS = frozenset(
    {
        "motorway",
        "motorway_link",
        "residential",
        "living_street",
        "service",
        "footway",
        "path",
        "unclassified",
    }
)
LANDMARK_RANK = {
    "roundabout": 0,
    "four_way": 1,
    "traffic_signal": 2,
    "named_place": 3,
    "arterial": 4,
}


def _way_allowed(highway: str, has_landmark: bool) -> bool:
    if highway in FORBIDDEN_STATION_HIGHWAYS:
        return False
    if highway in STATION_HIGHWAYS:
        return True
    if highway == "trunk" and has_landmark:
        return True
    return False


def snap_to_landmark_geometry(
    lat: float,
    lng: float,
    *,
    ways: list[dict],
    landmarks: list[dict],
    radius_m: float = SEARCH_RADIUS_M,
    landmark_near_m: float = BUS_LANDMARK_NEAR_M,
) -> tuple[LatLng, str, str] | None:
    """Pick best (point, kind, highway) on an allowed urban main street."""
    best: tuple[float, int, float, LatLng, str, str] | None = None
    # tuple sort key: (kind_rank, dist_seed, -) we minimize (rank, dist)

    def consider(pt: LatLng, kind: str, hw: str, seed_d: float) -> None:
        nonlocal best
        rank = LANDMARK_RANK.get(kind, 9)
        key = (rank, seed_d)
        if best is None or key < (best[0], best[1]):
            best = (rank, seed_d, 0.0, pt, kind, hw)

    nearby_lm = [
        lm
        for lm in landmarks
        if _hav_m(lat, lng, float(lm["lat"]), float(lm["lng"])) <= landmark_near_m
    ]

    for way in ways:
        hw = str(way.get("highway") or "")
        coords: list[tuple[float, float]] = list(way.get("coords") or [])
        if len(coords) < 2:
            continue
        # project seed
        best_proj = None
        best_pd = float("inf")
        for i in range(len(coords) - 1):
            proj = _project_point_to_segment(
                lat, lng, coords[i][0], coords[i][1], coords[i + 1][0], coords[i + 1][1]
            )
            d = _hav_m(lat, lng, proj.lat, proj.lng)
            if d < best_pd:
                best_pd = d
                best_proj = proj
        if best_proj is None or best_pd > radius_m:
            continue

        hit_lm = None
        hit_d = float("inf")
        for lm in nearby_lm:
            lm_lat, lm_lng = float(lm["lat"]), float(lm["lng"])
            # project landmark onto this way
            lm_best = None
            lm_pd = float("inf")
            for i in range(len(coords) - 1):
                proj = _project_point_to_segment(
                    lm_lat,
                    lm_lng,
                    coords[i][0],
                    coords[i][1],
                    coords[i + 1][0],
                    coords[i + 1][1],
                )
                d = _hav_m(lm_lat, lm_lng, proj.lat, proj.lng)
                if d < lm_pd:
                    lm_pd = d
                    lm_best = proj
            if lm_best is None or lm_pd > 80.0:
                continue
            if lm_pd < hit_d:
                hit_d = lm_pd
                hit_lm = (str(lm["kind"]), lm_best)

        has_lm = hit_lm is not None
        if not _way_allowed(hw, has_lm):
            continue
        if has_lm:
            kind, pt = hit_lm
            consider(pt, kind, hw, _hav_m(lat, lng, pt.lat, pt.lng))
        else:
            consider(best_proj, "arterial", hw, best_pd)

    if best is None:
        return None
    return best[3], best[4], best[5]


async def snap_to_landmark(
    lat: float,
    lng: float,
    *,
    radius_m: float = SEARCH_RADIUS_M,
) -> tuple[LatLng, str] | None:
    """Local arterial ways first; OSM API to enrich landmarks. No OSRM nearest."""
    segs = load_arterial_segments()
    ways = [{"highway": "secondary", "coords": coords} for coords in segs if len(coords) >= 2]
    local = snap_to_landmark_geometry(
        lat, lng, ways=ways, landmarks=[], radius_m=radius_m
    )
    # Prefer OSM enrichment when available so four-way/roundabout win over mid-block.
    osm = await _landmark_ways_from_osm_api(lat, lng, radius_m=radius_m)
    if osm is not None:
        mixed_ways, lms = osm
        hit = snap_to_landmark_geometry(
            lat, lng, ways=mixed_ways + ways, landmarks=lms, radius_m=radius_m
        )
        if hit is not None:
            pt, kind, _hw = hit
            return pt, kind
    if local is None:
        return None
    return local[0], local[1]
```

Implement `_landmark_ways_from_osm_api` by reusing `_snap_osm_api` XML parse:

- ways with `highway` in `STATION_HIGHWAYS` or `trunk`
- landmarks from: `junction=roundabout` / `highway=mini_roundabout` → `roundabout`; `highway=traffic_signals` nodes → `traffic_signal`; two allowed ways sharing a node → `four_way`; node with `public_transport=station` or `name` + `amenity=bus_station` → `named_place`

If OSM API fails, return `None` and keep local mid-block arterial.

**Do not** fall back to residential.

- [ ] **Step 4: Run tests**

```bat
.venv\Scripts\python.exe -m pytest tests\test_landmark_snap.py tests\test_arterial_local.py -v
```

Expected: PASS. Existing local arterial tests still pass (`snap_to_local_arterial` unchanged).

- [ ] **Step 5: Commit**

```bat
git add apps/api/app/services/arterial.py apps/api/tests/test_landmark_snap.py
git commit -m "feat(bus): snap stations to landmarks on urban main streets"
```

---

### Task 3: First-solve multi-station routes (no bus-home start)

**Files:**
- Modify: `apps/api/app/services/bus_optimize.py`
- Modify: `apps/api/tests/test_bus_optimize.py`
- Test: `apps/api/tests/test_bus_optimize.py`

**Interfaces:**
- Consumes: `cluster_passengers`, `build_station_seeds`, `order_stations_toward_destination`, `assign_passengers_to_nearest_station`, `arterial_svc.snap_to_landmark`, `BUS_MAX_STATIONS`
- Produces: `run_bus_optimize` first-solve path when `not req.stations or req.reset_stations`
  - each `DriverRoute.stops` = `[station, …, destination]` (no `kind=driver`)
  - up to 5 `BusStation` per bus
  - `metrics.stations_locked is True` on success
  - `metrics.stations_snapped` true only if every station `on_arterial`

- [ ] **Step 1: Write failing tests** (add to `test_bus_optimize.py`)

Keep `_stub_osrm`. Extend it to stub `snap_to_landmark`:

```python
def _stub_osrm(monkeypatch, *, geoms=None, snap=None, road=None, arterial=None, landmark=None):
    from app.services import arterial as arterial_mod
    from app.services import osrm as osrm_mod
    # existing _geoms, _snap, _road, _arterial ...
    async def _landmark(lat, lng, radius_m=1500.0):
        if landmark is not None:
            return landmark(lat, lng)
        if arterial is not None:
            pt = arterial(lat, lng)
            if pt is None:
                return None
            return pt, "arterial"
        return None
    monkeypatch.setattr(arterial_mod, "snap_to_landmark", _landmark)
    monkeypatch.setattr(arterial_mod, "snap_to_arterial", _arterial)
```

```python
@pytest.mark.asyncio
async def test_first_solve_route_starts_at_station_not_bus_home(monkeypatch):
    main = LatLng(lat=32.7022, lng=51.6491)
    _stub_osrm(
        monkeypatch,
        landmark=lambda lat, lng: (main, "four_way"),
        arterial=lambda lat, lng: main,
    )
    req = BusOptimizeRequest(
        buses=[NamedPoint(id="b1", lat=32.658, lng=51.670)],
        passengers=[
            NamedPoint(id=f"p{i}", lat=32.7020 + i * 0.0001, lng=51.6490)
            for i in range(3)
        ],
        destination=LatLng(lat=33.0554, lng=51.5065),
        reset_stations=True,
    )
    res = await run_bus_optimize(req)
    assert res.status == "ok"
    assert res.metrics.stations_locked is True
    r = res.routes[0]
    assert r.stops[0].kind == "station"
    assert all(s.kind != "driver" for s in r.stops)
    assert r.stops[-1].kind == "destination"
    assert r.stops[0].lat == pytest.approx(main.lat)
    assert r.driver_id == "b1"


@pytest.mark.asyncio
async def test_first_solve_caps_stations_at_five(monkeypatch):
    def _lm(lat, lng):
        return LatLng(lat=round(lat, 4), lng=round(lng, 4)), "arterial"

    _stub_osrm(monkeypatch, landmark=_lm, arterial=lambda lat, lng: LatLng(lat=lat, lng=lng))
    # two compact blobs + spread so k-means can make several seeds
    pax = []
    for k in range(8):
        pax.append(NamedPoint(id=f"a{k}", lat=32.70 + k * 0.002, lng=51.64))
        pax.append(NamedPoint(id=f"b{k}", lat=32.71 + k * 0.002, lng=51.66))
        pax.append(NamedPoint(id=f"c{k}", lat=32.69 + k * 0.002, lng=51.65))
    req = BusOptimizeRequest(
        buses=[NamedPoint(id="b1", lat=32.70, lng=51.65)],
        passengers=pax,
        destination=LatLng(lat=33.05, lng=51.50),
        reset_stations=True,
    )
    res = await run_bus_optimize(req)
    assert res.status == "ok"
    by_bus = [s for s in res.stations if s.bus_id == "b1"]
    assert 1 <= len(by_bus) <= 5
    assert len(res.routes) == 1
    n_st_stops = sum(1 for s in res.routes[0].stops if s.kind == "station")
    assert n_st_stops == len(by_bus)
```

Update `test_station_prefers_arterial_over_alley_snap` to stub `landmark` returning `main` (not OSRM). Existing tests that expect `stops == 3` with a driver stop **must be changed** in this task to expect station-first.

- [ ] **Step 2: Run tests — expect FAIL**

```bat
.venv\Scripts\python.exe -m pytest tests\test_bus_optimize.py::test_first_solve_route_starts_at_station_not_bus_home -v
```

Expected: FAIL (first stop is still `driver`).

- [ ] **Step 3: Implement first-solve in `bus_optimize.py`**

Replace the single-station `assign_buses_and_stations` loop for the empty/reset path:

```python
from app.domain.bus_stations import (
    assign_passengers_to_nearest_station,
    build_station_seeds,
    order_stations_toward_destination,
)
from app.models import BUS_MAX_STATIONS, BusStation, LandmarkKind, ...

async def _snap_landmark(lat: float, lng: float) -> tuple[LatLng, str] | None:
    return await arterial_svc.snap_to_landmark(lat, lng)

# inside run_bus_optimize, after clustering:
use_locked = bool(req.stations) and not req.reset_stations
if use_locked:
    ...  # Task 4
else:
    stations, routes, snapped = await _first_solve(
        buses, passengers, destination, clusters, dist_fn
    )
```

`_first_solve` sketch:

1. For each cluster `c` with `asg`-like bus: currently clustering does not bind a bus yet. Bind bus after stations: pick the unused bus whose home is nearest to the first ordered station (keep existing assignment quality). Simpler and spec-compatible: **assign cluster `i` to bus `i` if `len(clusters)<=len(buses)` after sorting clusters by size**, or reuse `assign_buses_and_stations` only for **bus↔cluster** with cluster centroid — do **not** use it to pick station coordinates.

Recommended binding (minimal):
- Place stations per cluster first (independent of bus home).
- Then assign buses to clusters with existing CP-SAT using cost = bus_home→S1 + S_last→dest (S1 is first ordered station). If `assign_buses_and_stations` is too single-station-shaped, add `assign_buses_to_station_lists` in `bus_assign.py` **or** call `assign_buses_to_clusters` after writing `station_lat/lng = first station` onto a temporary `PassengerCluster`.

Reuse `assign_buses_to_clusters` by setting each cluster's `station_lat/lng` to the **first ordered** snapped station.

2. Per cluster: `seeds = build_station_seeds(...)`. For each seed, `snap_to_landmark`. Drop unsapped seeds. If **no** seed snaps: skip this cluster as infeasible (if all clusters fail → status infeasible with Persian message «ایستگاه روی خیابان اصلی پیدا نشد»).
3. `groups = assign_passengers_to_nearest_station(indices, passengers, snapped_points)`. Drop empty. Order remaining with `order_stations_toward_destination`.
4. Build `BusStation` ids `s{n}` globally incrementing, `on_arterial=True`, `landmark_kind` from snap.
5. Route stops: each station then destination. `driver_id = bus.id`. `passenger_ids` = union of that bus's stations.

Do **not** call `osrm_svc.snap_to_road` in `snap_fn`.

- [ ] **Step 4: Run tests**

```bat
.venv\Scripts\python.exe -m pytest tests\test_bus_optimize.py -v
```

Expected: PASS. Fix any old tests that assumed a driver stop.

- [ ] **Step 5: Commit**

```bat
git add apps/api/app/services/bus_optimize.py apps/api/app/domain/bus_assign.py apps/api/tests/test_bus_optimize.py
git commit -m "feat(bus): first-solve multi-station routes starting at S1"
```

---

### Task 4: Later-solve hard lock (add / remove, no shuffle)

**Files:**
- Create: `apps/api/app/domain/bus_plan.py`
- Create: `apps/api/tests/test_bus_plan.py`
- Modify: `apps/api/app/services/bus_optimize.py` (branch `use_locked`)
- Test: `apps/api/tests/test_bus_plan.py`

**Interfaces:**
- Consumes: `BUS_NEW_STATION_MIN_M`, `BUS_EMPTY_STATION_KEEP_M`, `BUS_MAX_STATIONS`, `BUS_CAPACITY`, `haversine_m`, `snap_to_landmark` (async passed in)
- Produces:

```python
@dataclass
class PlanUpdate:
    stations: list[BusStation]
    added_ids: list[str]
    removed_ids: list[str]
    far_unplaced: list[str]  # passenger ids still >700 m with no new station

async def apply_locked_plan(
    buses: list[NamedPoint],
    passengers: list[NamedPoint],
    locked: list[BusStation],
    destination: LatLng,
    *,
    snap_fn: Callable[[float, float], Awaitable[tuple[LatLng, str] | None]],
) -> PlanUpdate:
    ...
```

Rules (exact):
1. Copy locked stations; **do not change lat/lng** of survivors.
2. Assign each passenger to nearest station whose `bus_id` still has `< BUS_CAPACITY` assigned passengers (count as you assign). If nearest bus is full, next nearest with spare seats.
3. After assignment, for any passenger whose distance to their station **> 700 m**: try add station if that passenger's candidate bus (nearest station's bus, else any bus with `<5` stations and spare seats) allows it. Snap at the **passenger coordinate**. On success, create new id `s{max_existing+1}` (parse numeric suffix; if ids are `s12`, next is `s13`). Re-assign only unassigned/far passengers; **do not move** old stations. Then re-order that bus's stations toward destination (reorder list, not coordinates).
4. Remove station if `passenger_ids` empty **and** every passenger is `>= 600 m` away (use current passenger list, not assignment).
5. Return updated stations.

- [ ] **Step 1: Write failing tests**

```python
"""Locked bus plan: stations do not shuffle."""

import pytest

from app.domain.bus_plan import apply_locked_plan
from app.models import BusStation, LatLng, NamedPoint


def _st(i, bus, lat, lng, pax=None):
    return BusStation(
        id=f"s{i}",
        lat=lat,
        lng=lng,
        passenger_ids=pax or [],
        bus_id=bus,
        on_arterial=True,
        landmark_kind="four_way",
    )


async def _snap_identity(lat, lng):
    return LatLng(lat=lat, lng=lng), "arterial"


@pytest.mark.asyncio
async def test_second_solve_keeps_coordinates_when_pax_shift_small():
    locked = [_st(1, "b1", 32.7022, 51.6491, ["p1"])]
    buses = [NamedPoint(id="b1", lat=32.70, lng=51.65)]
    pax = [NamedPoint(id="p1", lat=32.7024, lng=51.6493)]  # << 700 m
    dest = LatLng(lat=33.05, lng=51.50)
    out = await apply_locked_plan(buses, pax, locked, dest, snap_fn=_snap_identity)
    assert out.stations[0].id == "s1"
    assert out.stations[0].lat == pytest.approx(32.7022)
    assert out.stations[0].lng == pytest.approx(51.6491)
    assert out.added_ids == []
    assert "p1" in out.stations[0].passenger_ids


@pytest.mark.asyncio
async def test_far_passenger_adds_station_without_moving_old():
    locked = [_st(1, "b1", 32.7022, 51.6491, ["p1"])]
    buses = [NamedPoint(id="b1", lat=32.70, lng=51.65)]
    pax = [
        NamedPoint(id="p1", lat=32.7023, lng=51.6492),
        NamedPoint(id="p2", lat=32.7200, lng=51.6700),  # well over 700 m
    ]
    dest = LatLng(lat=33.05, lng=51.50)
    out = await apply_locked_plan(buses, pax, locked, dest, snap_fn=_snap_identity)
    assert any(s.id == "s1" and s.lat == pytest.approx(32.7022) for s in out.stations)
    assert len(out.stations) == 2
    assert len(out.added_ids) == 1
    new = next(s for s in out.stations if s.id != "s1")
    assert new.lat == pytest.approx(32.7200)


@pytest.mark.asyncio
async def test_no_sixth_station_when_bus_already_has_five():
    locked = [
        _st(i, "b1", 32.70 + i * 0.001, 51.65, [f"a{i}"]) for i in range(1, 6)
    ]
    buses = [NamedPoint(id="b1", lat=32.70, lng=51.65)]
    pax = [NamedPoint(id=f"a{i}", lat=32.70 + i * 0.001, lng=51.65) for i in range(1, 6)]
    pax.append(NamedPoint(id="far", lat=32.74, lng=51.70))
    dest = LatLng(lat=33.05, lng=51.50)
    out = await apply_locked_plan(buses, pax, locked, dest, snap_fn=_snap_identity)
    assert len(out.stations) == 5
    assert out.added_ids == []
    assert "far" in out.far_unplaced or any(
        "far" in s.passenger_ids for s in out.stations
    )


@pytest.mark.asyncio
async def test_empty_station_kept_if_passenger_within_600m():
    locked = [_st(1, "b1", 32.7022, 51.6491, [])]
    buses = [NamedPoint(id="b1", lat=32.70, lng=51.65)]
    pax = [NamedPoint(id="p1", lat=32.7040, lng=51.6491)]  # ~200 m
    dest = LatLng(lat=33.05, lng=51.50)
    out = await apply_locked_plan(buses, pax, locked, dest, snap_fn=_snap_identity)
    assert any(s.id == "s1" for s in out.stations)


@pytest.mark.asyncio
async def test_empty_station_removed_if_nobody_within_600m():
    locked = [
        _st(1, "b1", 32.7022, 51.6491, []),
        _st(2, "b1", 32.7100, 51.6600, ["p1"]),
    ]
    buses = [NamedPoint(id="b1", lat=32.70, lng=51.65)]
    pax = [NamedPoint(id="p1", lat=32.7100, lng=51.6600)]
    dest = LatLng(lat=33.05, lng=51.50)
    out = await apply_locked_plan(buses, pax, locked, dest, snap_fn=_snap_identity)
    ids = {s.id for s in out.stations}
    assert "s1" not in ids
    assert "s2" in ids
```

- [ ] **Step 2: Run tests — expect FAIL**

```bat
.venv\Scripts\python.exe -m pytest tests\test_bus_plan.py -v
```

Expected: FAIL (`app.domain.bus_plan` missing).

- [ ] **Step 3: Implement `bus_plan.py` and wire later-solve**

`apply_locked_plan` as specified. Use `haversine_m` for the 700 / 600 thresholds (spec: walk distance; Haversine is enough and deterministic).

In `run_bus_optimize`:

```python
if use_locked:
    update = await apply_locked_plan(
        buses, passengers, req.stations, destination, snap_fn=_snap_landmark
    )
    stations = update.stations
    # group by bus_id, order each bus toward dest, build routes (station stops + dest)
    locked_flag = True
    message = None
    if update.far_unplaced:
        message = (
            f"{len(update.far_unplaced)} مسافر از ایستگاه موجود دورتر از ۷۰۰ متر هستند "
            "و ایستگاه جدید ساخته نشد (سقف ۵ یا خیابان اصلی نبود)."
        )
else:
    ...
```

Build routes the same helper as first-solve: `_routes_from_stations(buses, stations, destination, dist_fn)`.

- [ ] **Step 4: Run tests**

```bat
.venv\Scripts\python.exe -m pytest tests\test_bus_plan.py tests\test_bus_optimize.py -v
```

Add one optimize-level test:

```python
@pytest.mark.asyncio
async def test_optimize_second_call_does_not_move_locked_station(monkeypatch):
    main = LatLng(lat=32.7022, lng=51.6491)
    _stub_osrm(monkeypatch, landmark=lambda lat, lng: (LatLng(lat=lat, lng=lng), "arterial"))
    locked = [
        BusStation(
            id="s1", lat=main.lat, lng=main.lng,
            passenger_ids=["p1"], bus_id="b1",
            on_arterial=True, landmark_kind="four_way",
        )
    ]
    req = BusOptimizeRequest(
        buses=[NamedPoint(id="b1", lat=32.70, lng=51.65)],
        passengers=[NamedPoint(id="p1", lat=32.7025, lng=51.6495)],
        destination=LatLng(lat=33.05, lng=51.50),
        stations=locked,
        reset_stations=False,
    )
    res = await run_bus_optimize(req)
    assert res.stations[0].lat == pytest.approx(main.lat)
    assert res.stations[0].lng == pytest.approx(main.lng)
    assert res.metrics.stations_locked is True
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bat
git add apps/api/app/domain/bus_plan.py apps/api/app/services/bus_optimize.py apps/api/tests/test_bus_plan.py apps/api/tests/test_bus_optimize.py
git commit -m "feat(bus): keep locked stations stable across optimize runs"
```

---

### Task 5: UI — send locked plan, Optimize again vs reset

**Files:**
- Modify: `apps/web/src/types.ts`
- Modify: `apps/web/src/api.ts`
- Modify: `apps/web/src/App.tsx`
- Modify: `README.md` (bus bullet)
- Test: no browser e2e in CI; verify with typecheck if available. Manual: Optimize twice.

**Interfaces:**
- Consumes: `BusStation` with optional `on_arterial`, `landmark_kind`; `optimizeBusRoutes(..., { reset_stations, stations })`
- Produces: UI control «بازنشانی ایستگاه‌ها»; Optimize دوباره sends current `busStations` and `reset_stations: false`

- [ ] **Step 1: Types + API**

`types.ts` — extend `BusStation`:

```typescript
export type LandmarkKind =
  | "roundabout"
  | "four_way"
  | "traffic_signal"
  | "named_place"
  | "arterial"
  | "none";

export interface BusStation {
  id: string;
  lat: number;
  lng: number;
  passenger_ids: string[];
  bus_id?: string | null;
  on_arterial?: boolean;
  landmark_kind?: LandmarkKind;
}
```

`BusOptimizeMetrics.stations_locked?: boolean`

`api.ts`:

```typescript
export async function optimizeBusRoutes(
  buses: Point[],
  passengers: Point[],
  destination: LatLng,
  opts?: { resetStations?: boolean; stations?: BusStation[] },
): Promise<BusOptimizeResponse> {
  const body = {
    buses,
    passengers,
    destination,
    reset_stations: opts?.resetStations ?? false,
    stations: opts?.resetStations ? [] : (opts?.stations ?? []),
  };
  // existing fetch to /optimize-bus
}
```

- [ ] **Step 2: App.tsx Optimize vs reset**

In `runOptimize` bus branch:

```typescript
const res = await optimizeBusRoutes(
  bFix.points,
  pFix.points,
  activeDestination,
  { resetStations: false, stations: busStations },
);
```

Add `resetBusStations` handler used by a new button (only `isBus`):

```typescript
const resetAndOptimizeBus = async () => {
  // same guards as runOptimize
  const res = await optimizeBusRoutes(
    bFix.points,
    pFix.points,
    activeDestination,
    { resetStations: true, stations: [] },
  );
  // same result handling as runOptimize
};
```

Button copy (Persian, next to Optimize):

- `بازنشانی ایستگاه‌ها` — `title="ایستگاه‌ها از نو روی خیابان اصلی ساخته می‌شوند"`
- Disable when `busy` or `!canOptimize`
- Style: outline/violet-secondary so it is not confused with «Optimize دوباره»

Hint after later solve: if `res.metrics.stations_locked` then mention ایستگاه‌های قبلی حفظ شدند.

Busy text may stay; optional: «در حال به‌روزرسانی مسیر روی ایستگاه‌های قفل‌شده…» when `busStations.length > 0`.

- [ ] **Step 3: MapView popup (small)**

When rendering a station, if `landmark_kind` exists on the matching `stations` entry, show a short Persian label:

```typescript
const LANDMARK_FA: Record<string, string> = {
  roundabout: "میدان",
  four_way: "چهارراه",
  traffic_signal: "چراغ راهنما",
  named_place: "مکان شاخص",
  arterial: "خیابان اصلی",
  none: "",
};
```

No drag-snap in this task unless `Marker` already supports `draggable` — **YAGNI: skip drag** unless already wired. Spec allows drag later; do not add it here.

- [ ] **Step 4: README**

Replace the bus station bullet with:

```markdown
- مسیر اتوبوس: `ایستگاه۱ → … → ایستگاه≤۵ → مقصد` (بدون مبدأ منزل). ایستگاه‌ها روی خیابان اصلی (چهارراه/چراغ/میدان ترجیح). Optimize بعدی مختصات را عوض نمی‌کند مگر «بازنشانی ایستگاه‌ها».
```

- [ ] **Step 5: Manual check + commit**

Restart API (reload) and Web. Load bus demo → Optimize → note station coords → move nothing, Optimize دوباره → coords identical. Click بازنشانی → stations may move to landmarks.

```bat
git add apps/web/src/types.ts apps/web/src/api.ts apps/web/src/App.tsx apps/web/src/components/MapView.tsx README.md
git commit -m "feat(bus): persist locked stations in Optimize and add reset action"
```

---

## Spec coverage (self-review)

| Spec requirement | Task |
|------------------|------|
| Route `S1…→dest`, no bus home | 3 |
| Max 5 stations, not required to fill | 3 (`build_station_seeds` + cap test) |
| Hard lock coordinates | 4 |
| Add if >700 m and <5 | 4 |
| Remove empty + 600 m | 4 |
| Capacity 44 assignment | 4 |
| Highways + trunk-with-landmark | 2 |
| Forbidden alley/motorway | 2 |
| Landmark rank | 2 |
| No OSRM nearest placement | 2–3 |
| `reset_stations` API | 1, 3, 4, 5 |
| UI reset vs Optimize دوباره | 5 |
| Persian messages | 3 (no arterial), 4 (far unplaced) |
| Drag-snap | **Out of this plan** (spec allowed; YAGNI until markers are draggable) |

## Placeholder scan

No TBD / “handle edge cases later”. Drag is explicitly deferred. Landmark OSM XML helper is specified in Task 2.

## Type names (locked)

`BUS_MAX_STATIONS`, `BUS_NEW_STATION_MIN_M`, `BUS_EMPTY_STATION_KEEP_M`, `BUS_LANDMARK_NEAR_M`, `LandmarkKind`, `BusStation.on_arterial`, `BusStation.landmark_kind`, `BusOptimizeRequest.reset_stations`, `BusOptimizeRequest.stations`, `BusOptimizeMetrics.stations_locked`, `snap_to_landmark_geometry`, `snap_to_landmark`, `apply_locked_plan`, `PlanUpdate`.
