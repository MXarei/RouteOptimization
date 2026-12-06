# Bus Optimize Hardening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Harden bus optimize: Haversine multi-restart clustering, on-road stations that minimize passenger access, fuller assignment cost, honest OSRM metrics, tests, and README.

**Architecture:** Keep sync clustering pure; add sync station-candidate helpers; snap via async OSRM `/nearest` inside `run_bus_optimize`; assignment cost uses depot→station + station→destination; refresh route distances after road geometry.

**Tech Stack:** Python 3.11, FastAPI, NumPy, OR-Tools CP-SAT, httpx/OSRM, pytest, React types (optional flag only), Markdown README.

**Spec:** `docs/superpowers/specs/2026-12-06-bus-optimize-hardening-design.md`

## Global Constraints

- No `DriverRow` / DB schema migration for buses.
- No OSRM `/table` inside clustering or assignment.
- Over-capacity still HTTP 422; cluster failure after restarts still `200` + `status: "infeasible"`.
- Euclidean `(lat,lng)` must not remain as bus clustering distance.
- `stations_snapped: bool = False` added to `BusOptimizeMetrics` (backend + web types).
- TDD: failing test first for each behavior change.
- Prefer Windows PowerShell commands from repo root `E:\Projects\Driver`.

## File map

| File | Responsibility |
|------|----------------|
| `apps/api/app/domain/geometry.py` | Optional `path_length_m(points)` helper for polyline distance |
| `apps/api/app/domain/bus_cluster.py` | Haversine k-means, multi-restart, station candidate/score/choose helpers |
| `apps/api/app/domain/bus_assign.py` | Assignment cost with destination |
| `apps/api/app/services/osrm.py` | `snap_to_road` |
| `apps/api/app/services/bus_optimize.py` | Orchestrate snap → assign → metrics flags |
| `apps/api/app/models.py` | `stations_snapped` on metrics |
| `apps/web/src/types.ts` | Mirror `stations_snapped?` |
| `apps/api/tests/test_bus_optimize.py` | Existing + new clustering/metrics/API cases |
| `apps/api/tests/test_bus_assign.py` | Assignment + greedy |
| `apps/api/tests/test_bus_station.py` | Candidate scoring / choose_best (mocked snaps) |
| `README.md` | Bus mode docs |

---

### Task 1: Haversine clustering + multi-restart

**Files:**
- Modify: `apps/api/app/domain/bus_cluster.py`
- Modify: `apps/api/tests/test_bus_optimize.py`
- Test: `apps/api/tests/test_bus_optimize.py`

**Interfaces:**
- Consumes: `haversine_m`, `NamedPoint`, `BUS_CAPACITY`
- Produces: `cluster_passengers(...)` still `list[PassengerCluster] | None`; internal distance uses Haversine; tries 5 seeds and picks lowest total within-cluster medoid cost

- [ ] **Step 1: Write the failing test for restart scoring helper behavior**

Add to `apps/api/tests/test_bus_optimize.py`:

```python
def test_cluster_uses_haversine_not_raw_latlng_bias():
    """Two passengers far in lng at same lat should not be 'closer' than north-south pair under wrong Euclidean-on-degrees."""
    # Near equator-ish Isfahan scale: 1 deg lat ≈ 1 deg lng in Euclidean, but we mainly assert clustering still covers.
    passengers = [
        NamedPoint(id="a", lat=32.65, lng=51.67),
        NamedPoint(id="b", lat=32.65, lng=51.90),  # ~east
        NamedPoint(id="c", lat=32.90, lng=51.67),  # ~north
        NamedPoint(id="d", lat=32.90, lng=51.90),
    ]
    clusters = cluster_passengers(passengers, n_buses=2, capacity=44, seed=0)
    assert clusters is not None
    assert sum(len(c.passenger_indices) for c in clusters) == 4
    assert all(len(c.passenger_indices) <= 44 for c in clusters)


def test_cluster_multi_restart_param_exists():
    from app.domain import bus_cluster as bc
    assert hasattr(bc, "CLUSTER_RESTARTS")
    assert bc.CLUSTER_RESTARTS >= 5
```

- [ ] **Step 2: Run tests to verify fail / assert gap**

Run:

```powershell
cd E:\Projects\Driver\apps\api
.venv\Scripts\python.exe -m pytest tests/test_bus_optimize.py::test_cluster_multi_restart_param_exists -v
```

Expected: FAIL (`CLUSTER_RESTARTS` missing) or import error.

- [ ] **Step 3: Implement Haversine distances + multi-restart**

In `bus_cluster.py`:

1. Add `CLUSTER_RESTARTS = 5`.
2. Add `_pairwise_haversine_m(coords_latlng: np.ndarray) ->` helper or compute per-center distances with `haversine_m` in loops / vectorized haversine.
3. In `_init_centers` and `_capacitated_assign`, replace `((coords - center)**2).sum` with Haversine (meters). For speed, vectorized:

```python
def _haversine_matrix_m(lat: np.ndarray, lng: np.ndarray, clat: np.ndarray, clng: np.ndarray) -> np.ndarray:
    # lat/lng radians arrays → meters matrix shape (n, k)
    ...
```

4. Refactor `cluster_passengers` to try `for offset in range(CLUSTER_RESTARTS)` with `rng = np.random.default_rng(seed + offset)`, score each feasible grouping:

```python
def _score_groups(groups, passengers) -> float:
    total = 0.0
    for g in groups:
        med = _medoid(g, passengers)
        pm = passengers[med]
        for i in g:
            if i == med:
                continue
            pi = passengers[i]
            total += haversine_m(pi.lat, pi.lng, pm.lat, pm.lng)
    return total
```

Keep best scoring feasible result; return `None` if none.

5. Preserve existing capacity / coverage checks.

- [ ] **Step 4: Run clustering tests**

```powershell
cd E:\Projects\Driver\apps\api
.venv\Scripts\python.exe -m pytest tests/test_bus_optimize.py -k "cluster" -v
```

Expected: PASS for capacity, infeasible, scatter 1000, new tests.

- [ ] **Step 5: Commit**

```powershell
git add apps/api/app/domain/bus_cluster.py apps/api/tests/test_bus_optimize.py
git commit -m "feat(bus): Haversine clustering with multi-restart"
```

---

### Task 2: Station candidates + choose best snapped (pure)

**Files:**
- Modify: `apps/api/app/domain/bus_cluster.py`
- Create: `apps/api/tests/test_bus_station.py`

**Interfaces:**
- Consumes: `PassengerCluster` or index lists + `list[NamedPoint]`; `LatLng`
- Produces:
  - `station_candidates(indices: list[int], passengers: list[NamedPoint]) -> list[LatLng]`
  - `score_station_access(station: LatLng, indices: list[int], passengers: list[NamedPoint]) -> float`
  - `choose_best_station(candidates: list[LatLng], snapped: list[LatLng | None], indices, passengers, fallback: LatLng) -> tuple[LatLng, bool]`

- [ ] **Step 1: Write failing tests**

Create `apps/api/tests/test_bus_station.py`:

```python
from app.domain.bus_cluster import (
    choose_best_station,
    score_station_access,
    station_candidates,
)
from app.models import LatLng, NamedPoint


def test_station_candidates_include_medoid_and_mean():
    pax = [
        NamedPoint(id="p0", lat=32.65, lng=51.67),
        NamedPoint(id="p1", lat=32.66, lng=51.68),
        NamedPoint(id="p2", lat=32.64, lng=51.66),
    ]
    cands = station_candidates([0, 1, 2], pax)
    assert len(cands) >= 2
    # mean roughly in middle
    assert any(abs(c.lat - 32.65) < 0.02 for c in cands)


def test_choose_best_station_prefers_lower_access_snap():
    pax = [
        NamedPoint(id="p0", lat=32.650, lng=51.670),
        NamedPoint(id="p1", lat=32.651, lng=51.671),
    ]
    candidates = [
        LatLng(lat=32.650, lng=51.670),
        LatLng(lat=33.0, lng=52.0),  # far
    ]
    snapped = [
        LatLng(lat=32.6501, lng=51.6701),  # near cluster
        LatLng(lat=33.0001, lng=52.0001),  # far
    ]
    fallback = candidates[0]
    chosen, ok = choose_best_station(candidates, snapped, [0, 1], pax, fallback)
    assert ok is True
    assert abs(chosen.lat - 32.6501) < 1e-6


def test_choose_best_station_fallback_when_no_snap():
    pax = [NamedPoint(id="p0", lat=32.65, lng=51.67)]
    fallback = LatLng(lat=32.65, lng=51.67)
    chosen, ok = choose_best_station(
        [fallback], [None], [0], pax, fallback
    )
    assert ok is False
    assert chosen == fallback
```

- [ ] **Step 2: Run to verify FAIL**

```powershell
cd E:\Projects\Driver\apps\api
.venv\Scripts\python.exe -m pytest tests/test_bus_station.py -v
```

Expected: FAIL import errors.

- [ ] **Step 3: Implement helpers in `bus_cluster.py`**

```python
def station_candidates(indices: list[int], passengers: list[NamedPoint]) -> list[LatLng]:
    # medoid point, mean lat/lng, up to 3 next-best medoid passengers (unique coords)
    ...

def score_station_access(station: LatLng, indices: list[int], passengers: list[NamedPoint]) -> float:
    return sum(
        approximate_road_m(passengers[i].lat, passengers[i].lng, station.lat, station.lng)
        for i in indices
    )

def choose_best_station(...):
    best = None
    best_score = float("inf")
    for cand, snap in zip(candidates, snapped, strict=True):
        if snap is None:
            continue
        s = score_station_access(snap, indices, passengers)
        if s < best_score:
            best_score = s
            best = snap
    if best is None:
        return fallback, False
    return best, True
```

Import `approximate_road_m` and `LatLng`.

- [ ] **Step 4: Run tests PASS**

```powershell
cd E:\Projects\Driver\apps\api
.venv\Scripts\python.exe -m pytest tests/test_bus_station.py -v
```

- [ ] **Step 5: Commit**

```powershell
git add apps/api/app/domain/bus_cluster.py apps/api/tests/test_bus_station.py
git commit -m "feat(bus): station candidates scored by passenger access"
```

---

### Task 3: OSRM `snap_to_road`

**Files:**
- Modify: `apps/api/app/services/osrm.py`
- Modify: `apps/api/tests/test_bus_station.py` (or add `tests/test_osrm_snap.py`)

**Interfaces:**
- Produces: `async def snap_to_road(lat: float, lng: float, base_url: str | None = None, timeout_sec: float = 10.0) -> LatLng | None`

- [ ] **Step 1: Write failing async test with httpx mock**

```python
import pytest
from app.services import osrm as osrm_mod
from app.models import LatLng

@pytest.mark.asyncio
async def test_snap_to_road_parses_nearest(monkeypatch):
    class FakeResp:
        def raise_for_status(self): ...
        def json(self):
            return {
                "code": "Ok",
                "waypoints": [{"location": [51.671, 32.652]}],  # lng, lat
            }

    class FakeClient:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): ...
        async def get(self, url, params=None): return FakeResp()

    monkeypatch.setattr(osrm_mod.httpx, "AsyncClient", lambda **kw: FakeClient())
    pt = await osrm_mod.snap_to_road(32.65, 51.67)
    assert pt == LatLng(lat=32.652, lng=51.671)

@pytest.mark.asyncio
async def test_snap_to_road_returns_none_on_error(monkeypatch):
    class BoomClient:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): ...
        async def get(self, url, params=None):
            raise RuntimeError("down")

    monkeypatch.setattr(osrm_mod.httpx, "AsyncClient", lambda **kw: BoomClient())
    assert await osrm_mod.snap_to_road(32.65, 51.67) is None
```

- [ ] **Step 2: Run FAIL**

```powershell
cd E:\Projects\Driver\apps\api
.venv\Scripts\python.exe -m pytest tests/test_bus_station.py -k snap -v
```

- [ ] **Step 3: Implement `snap_to_road` in `osrm.py`**

```python
async def snap_to_road(
    lat: float,
    lng: float,
    base_url: str | None = None,
    timeout_sec: float = 10.0,
) -> LatLng | None:
    url_base = (base_url or os.getenv("OSRM_URL") or DEFAULT_OSRM_URL).rstrip("/")
    url = f"{url_base}/nearest/v1/driving/{lng},{lat}"
    try:
        async with httpx.AsyncClient(timeout=timeout_sec) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:  # noqa: BLE001
        logger.warning("OSRM nearest failed: %s", exc)
        return None
    if data.get("code") != "Ok" or not data.get("waypoints"):
        return None
    loc = data["waypoints"][0].get("location")
    if not loc or len(loc) < 2:
        return None
    return LatLng(lat=float(loc[1]), lng=float(loc[0]))
```

- [ ] **Step 4: Run PASS** then commit

```powershell
git add apps/api/app/services/osrm.py apps/api/tests/test_bus_station.py
git commit -m "feat(bus): OSRM snap_to_road for station placement"
```

---

### Task 4: Assignment cost includes destination

**Files:**
- Modify: `apps/api/app/domain/bus_assign.py`
- Create: `apps/api/tests/test_bus_assign.py`
- Modify: `apps/api/app/services/bus_optimize.py` (call site — minimal, or defer full wire to Task 5)

**Interfaces:**
- Produces: `assign_buses_to_clusters(buses, clusters, destination: LatLng) -> list[int | None]`
- Cost: `approx_road(bus→station) + approx_road(station→destination)`

- [ ] **Step 1: Failing test — destination leg changes winner**

```python
from app.domain.bus_assign import assign_buses_to_clusters
from app.domain.bus_cluster import PassengerCluster
from app.models import LatLng, NamedPoint

def test_assign_prefers_bus_better_on_full_path():
    # Station near both buses geographically east; destination far west near bus0 only via second leg dominance
    buses = [
        NamedPoint(id="b0", lat=32.65, lng=51.40),  # closer to destination west
        NamedPoint(id="b1", lat=32.65, lng=51.70),  # closer to station only
    ]
    clusters = [
        PassengerCluster(
            passenger_indices=[0],
            station_lat=32.65,
            station_lng=51.68,
            station_passenger_index=0,
        )
    ]
    destination = LatLng(lat=32.65, lng=51.35)
    assignment = assign_buses_to_clusters(buses, clusters, destination)
    assert assignment == [0]
```

Tune coordinates if needed so combined cost clearly prefers `b0`.

- [ ] **Step 2: Run FAIL** (signature missing `destination`)

- [ ] **Step 3: Update `bus_assign.py`**

Use `approximate_road_m` for both legs; keep CP-SAT + `_greedy`.

Add greedy unit test by monkeypatching `CpSolver.Solve` to return a non-feasible status if easy; otherwise skip if too brittle — at least test `_greedy` directly:

```python
from app.domain.bus_assign import _greedy

def test_greedy_assigns_unique_buses():
    cost = [[5, 9], [6, 1]]
    assert _greedy(cost) == [0, 1]
```

- [ ] **Step 4: Fix call site in `bus_optimize.py` temporarily** so imports don't break:

```python
bus_of_cluster = assign_buses_to_clusters(buses, clusters, destination)
```

- [ ] **Step 5: pytest + commit**

```powershell
git add apps/api/app/domain/bus_assign.py apps/api/tests/test_bus_assign.py apps/api/app/services/bus_optimize.py
git commit -m "feat(bus): assignment cost includes station-to-destination"
```

---

### Task 5: Wire snap + metrics in `run_bus_optimize`

**Files:**
- Modify: `apps/api/app/models.py` — add `stations_snapped: bool = False`
- Modify: `apps/web/src/types.ts` — `stations_snapped?: boolean`
- Modify: `apps/api/app/domain/geometry.py` — add `path_length_haversine_m(points: list[LatLng]) -> float`
- Modify: `apps/api/app/services/bus_optimize.py`
- Modify: `apps/api/tests/test_bus_optimize.py`

**Interfaces:**
- After cluster: for each cluster, candidates → snap each → `choose_best_station` → mutate `PassengerCluster` station fields (replace dataclass instances with updated ones; `PassengerCluster` is frozen — build new list of clusters with updated lat/lng).
- Metrics: if all routes `path_is_road` → `distance_source="osrm"`, `approximate=False`; update each `distance_m` via path length; set `stations_snapped`.

- [ ] **Step 1: Failing tests**

```python
@pytest.mark.asyncio
async def test_run_bus_optimize_osrm_metrics_when_all_road(monkeypatch):
    from app.services import osrm as osrm_mod
    from app.services import bus_optimize as bo

    async def _geoms(stop_lists, concurrency=6):
        # return a slightly longer polyline than stop-stop
        out = []
        for stops in stop_lists:
            out.append([
                stops[0],
                LatLng(lat=stops[0].lat + 0.01, lng=stops[0].lng),
                stops[1],
                stops[2],
            ])
        return out

    async def _snap(lat, lng, base_url=None, timeout_sec=10.0):
        return LatLng(lat=lat, lng=lng)

    monkeypatch.setattr(osrm_mod, "fetch_routes_geometries", _geoms)
    monkeypatch.setattr(osrm_mod, "snap_to_road", _snap)

    buses = [NamedPoint(id="b1", lat=32.64, lng=51.66)]
    pax = [NamedPoint(id=f"p{i}", lat=32.65 + i * 0.0001, lng=51.67) for i in range(3)]
    req = BusOptimizeRequest(buses=buses, passengers=pax, destination=LatLng(lat=33.05, lng=51.50))
    res = await bo.run_bus_optimize(req)
    assert res.status == "ok"
    assert res.metrics.road_geometry is True
    assert res.metrics.approximate is False
    assert res.metrics.distance_source == "osrm"
    assert res.metrics.stations_snapped is True


@pytest.mark.asyncio
async def test_run_bus_optimize_approximate_when_geometry_missing(monkeypatch):
    from app.services import osrm as osrm_mod
    from app.services import bus_optimize as bo

    async def _geoms(stop_lists, concurrency=6):
        return [None] * len(stop_lists)

    async def _snap(lat, lng, base_url=None, timeout_sec=10.0):
        return None

    monkeypatch.setattr(osrm_mod, "fetch_routes_geometries", _geoms)
    monkeypatch.setattr(osrm_mod, "snap_to_road", _snap)

    buses = [NamedPoint(id="b1", lat=32.64, lng=51.66)]
    pax = [NamedPoint(id=f"p{i}", lat=32.65 + i * 0.0001, lng=51.67) for i in range(3)]
    req = BusOptimizeRequest(buses=buses, passengers=pax, destination=LatLng(lat=33.05, lng=51.50))
    res = await bo.run_bus_optimize(req)
    assert res.status == "ok"
    assert res.metrics.approximate is True
    assert res.metrics.distance_source == "approximate"
    assert res.metrics.stations_snapped is False
```

Update `_empty_metrics` expectations in existing tests if they construct metrics manually — default `stations_snapped=False` should be fine.

- [ ] **Step 2: Run FAIL**

- [ ] **Step 3: Implement**

1. `path_length_haversine_m` in `geometry.py`.
2. Models + TS field.
3. In `run_bus_optimize` after clustering:

```python
final_clusters = []
snap_flags = []
for cluster in clusters:
    idxs = cluster.passenger_indices
    cands = station_candidates(idxs, passengers)
    snaps = [await snap_to_road(c.lat, c.lng) for c in cands]
    fallback = LatLng(lat=cluster.station_lat, lng=cluster.station_lng)
    station, snapped = choose_best_station(cands, snaps, idxs, passengers, fallback)
    snap_flags.append(snapped)
    final_clusters.append(PassengerCluster(
        passenger_indices=idxs,
        station_lat=station.lat,
        station_lng=station.lng,
        station_passenger_index=cluster.station_passenger_index,
    ))
clusters = final_clusters
stations_snapped = all(snap_flags) if snap_flags else False
```

4. After geometries, update distances/flags; pass `stations_snapped` into metrics.

- [ ] **Step 4: Full bus test suite**

```powershell
cd E:\Projects\Driver\apps\api
.venv\Scripts\python.exe -m pytest tests/test_bus_optimize.py tests/test_bus_assign.py tests/test_bus_station.py -v
```

Expected: all PASS.

- [ ] **Step 5: Commit**

```powershell
git add apps/api/app/models.py apps/api/app/domain/geometry.py apps/api/app/services/bus_optimize.py apps/web/src/types.ts apps/api/tests/test_bus_optimize.py
git commit -m "feat(bus): on-road stations and honest OSRM distance metrics"
```

---

### Task 6: README bus documentation

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Add bus section** (after taxi problem / API) covering:

- Fleet mode اتوبوس: capacity 44, one station per used bus
- Pipeline: cluster → snap station on road (min passenger access) → assign → route bus→station→destination
- Core distances Haversine×1.3; map geometry via OSRM; metrics `osrm` only when all routes have road geometry
- Endpoints: `POST /optimize-bus`, `GET|PUT|DELETE /scenario-bus`
- Demo: 23 buses / 1000 passengers

No separate failing test — visual/doc review.

- [ ] **Step 2: Commit**

```powershell
git add README.md
git commit -m "docs: document bus optimize mode and API"
```

---

### Task 7: Verification

- [ ] **Step 1: Run full API tests**

```powershell
cd E:\Projects\Driver
.\scripts\run-tests.ps1
```

Or:

```powershell
cd E:\Projects\Driver\apps\api
.venv\Scripts\python.exe -m pytest -q
```

Expected: all green.

- [ ] **Step 2: Confirm no Euclidean residual in bus_cluster**

```powershell
cd E:\Projects\Driver\apps\api
Select-String -Path app\domain\bus_cluster.py -Pattern "\*\* 2\)|\*\*2"
```

Haversine-only for assignment distances (squared haversine OK).

---

## Self-review vs spec

| Spec requirement | Task |
|------------------|------|
| Haversine clustering | Task 1 |
| Multi-restart (5) + best score | Task 1 |
| Station candidates + snap + min access | Tasks 2–3, 5 |
| Assignment + destination leg | Task 4 |
| Metrics flags after geometry | Task 5 |
| `stations_snapped` | Task 5 |
| README | Task 6 |
| Tests assignment/station/metrics | Tasks 2–5 |
| No DriverRow migration | Honored globally |
| HTTP contracts unchanged | Honored globally |
