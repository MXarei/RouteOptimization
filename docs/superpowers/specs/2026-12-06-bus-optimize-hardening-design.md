# Bus Optimize Hardening — Design Spec

**Date:** 2026-12-06  
**Status:** Approved for planning  
**Scope:** Option C — distance consistency, fuller assignment objective, station-on-road with passenger access, multi-restart clustering, tests + README.  
**Out of scope:** Independent `Bus` DB model / `DriverRow` refactor; taxi `quality`/`direction` for bus; OSM road-class filtering (arterial vs local).

---

## Problem

Bus mode works as a second fleet pipeline (cluster → medoid station → assign bus → 3-stop route) but has quality gaps:

1. Clustering uses Euclidean distance on raw `(lat, lng)` while medoid/assignment use Haversine.
2. Assignment minimizes only depot → station, ignoring station → destination.
3. Metrics stay `approximate` even when OSRM road geometry succeeds.
4. Clustering can randomly fail on feasible instances (single seed).
5. Station = passenger medoid can land inside a block/house, not on a street accessible to the whole cluster.

## Goals

- Unify core distances on Haversine / `approximate_road_m`.
- Assignment cost = depot→station + station→destination.
- After road geometry attach, refresh `distance_m` and set `distance_source` / `approximate` honestly.
- Multi-restart clustering before declaring infeasible.
- Place each station on the road network, choosing a point that minimizes total passenger access within the cluster (squares/intersections OK if on the network).
- Document bus API in README; add assignment / metrics / restart tests.
- Keep HTTP contracts: over-capacity → `422`; post-restart cluster failure → `200` + `status: "infeasible"`.

## Non-goals

- Migrating buses off `DriverRow` / scenario name `اتوبوس`.
- Using OSRM `/table` inside clustering or assignment for the large demo (23×1000).
- Distinguishing “main arterial” vs any driveable road (nearest road is enough).
- Frontend redesign beyond consuming any new metric flags.

---

## Architecture

```
passengers + buses + destination
        │
        ▼
 cluster_passengers (Haversine, multi-restart)
        │
        ▼
 pick_station_on_road (candidates → OSRM nearest → min Σ pax access)
        │
        ▼
 assign_buses_to_clusters (cost = approx_road depot→st + st→dest)
        │
        ▼
 build routes (3 stops, approx distance)
        │
        ▼
 attach OSRM route geometries → update distance_m + metrics flags
```

No schema migration. Existing `BusStation`, `DriverRoute`, and `/optimize-bus` shapes remain; optional metric field for snap success may be added.

---

## Component design

### 1. Clustering (`apps/api/app/domain/bus_cluster.py`)

- Replace squared Euclidean on `(lat, lng)` in k-means++ init and `_capacitated_assign` with Haversine-based distances (squared Haversine meters is fine for ordering).
- `cluster_passengers(..., seed=42)` tries seeds `seed .. seed+N-1` (N=5).
- Among feasible restarts, pick the one with lowest total within-cluster distance to provisional medoid (or to mean center); first feasible is OK only as tie-break after scoring.
- If all restarts fail → `None` (caller returns infeasible).
- Keep capacity and `k ≤ n_buses` invariants.

### 2. Station on road + access for all (`bus_cluster.py` helpers + `osrm.py` + async orchestration in `bus_optimize.py`)

`cluster_passengers` stays **sync** and returns clusters with a provisional medoid. Road snap is **async** and runs in `run_bus_optimize` after clustering (OSRM HTTP).

Shared pure helpers (sync, testable without network):

- `station_candidates(cluster, passengers) -> list[LatLng]` — medoid, geographic mean, up to 3 next-best medoid passengers.
- `score_station_access(station, passenger_points) -> float` — `sum(approximate_road_m(...))`.
- `choose_best_snapped_station(candidates, snap_results, passengers) -> (LatLng, snapped: bool)` — among candidates with a successful snap, pick min access score; if none snapped, return provisional medoid with `snapped=False`.

OSRM:

- `async def snap_to_road(lat, lng) -> LatLng | None` via `GET /nearest/v1/driving/{lng},{lat}`.

Orchestration in `run_bus_optimize`:

1. Cluster.
2. For each cluster, build candidates → `snap_to_road` each → choose best → write final `station_lat/lng` onto the cluster (or a mutable station record used downstream).
3. Assign buses using final stations.
4. Build routes/metrics.

Add `stations_snapped: bool = False` on `BusOptimizeMetrics` (true iff every station used a successful snap). Frontend may ignore it initially.

### 3. Assignment (`apps/api/app/domain/bus_assign.py`)

- Signature becomes  
  `assign_buses_to_clusters(buses, clusters, destination) -> list[int | None]`.
- Cost matrix entry `(b, c)`:  
  `int(round(approximate_road_m(bus, station) + approximate_road_m(station, destination)))`.
- CP-SAT + greedy fallback unchanged aside from cost source.

### 4. Metrics / geometry (`apps/api/app/services/bus_optimize.py`)

- Initial `distance_m` = sum of two `approximate_road_m` legs.
- After `_attach_road_geometries`:
  - For each route with `path_is_road` and `len(path) >= 2`, set `distance_m` to sum of Haversine along consecutive path points.
  - If **all** routes have `path_is_road`: `distance_source="osrm"`, `approximate=False`.
  - Else: keep `distance_source="approximate"`, `approximate=True` (mixed fleet distances stay conservative).
- Recompute total/mean/max from final `distance_m`.
- Pass `destination` into assignment; run station snap after clustering, before assignment.

### 5. Docs & tests

**README:** document bus problem (capacity 44, one station per bus trip), endpoints `/optimize-bus`, `/scenario-bus`, and distance/snap behavior.

**Tests:**

- Clustering still respects capacity; 1000/23 scatter still covers.
- Assignment prefers bus that wins on combined depot→station→destination cost (constructed fixture).
- Greedy path covered (force non-optimal CP-SAT status via monkeypatch if practical).
- `run_bus_optimize`: mocked road geometry → osrm metrics; failed geometry → approximate.
- Station selection: with mocked `snap_to_road`, chosen station is snapped and minimizes access vs a worse candidate.
- Multi-restart: if practical via monkeypatch of a single attempt failing then succeeding; otherwise document retry count behavior in unit test of the restart loop.

---

## Error handling

| Case | Behavior |
|------|----------|
| `\|P\| > 44×\|B\|` | Pydantic → HTTP 422 (unchanged) |
| All cluster restarts fail | `200`, `status: "infeasible"`, Persian message |
| Assignment incomplete | `200`, `status: "infeasible"` |
| OSRM nearest fail | Fallback medoid; continue optimize |
| OSRM route geometry fail | Keep approximate distances/flags |

---

## Testing strategy

- Prefer unit tests with monkeypatched OSRM (no network).
- Keep existing API TestClient tests green; update assertions where metrics flags change under mocks.
- No frontend test requirement in this scope.

---

## Implementation order

1. Haversine clustering + multi-restart + tests  
2. `snap_to_road` + candidate station picker + tests  
3. Assignment cost with destination + tests  
4. Metrics update after geometry + service/API tests  
5. README  

---

## Success criteria

- Euclidean lat/lng no longer used for bus clustering distances.
- Feasible large scatter less likely to return spurious infeasible (5 restarts).
- Stations prefer on-road points that minimize total passenger access when OSRM works.
- Assignment accounts for trip to destination.
- Successful full-road geometry ⇒ metrics not labeled approximate.
- README mentions bus mode; assignment/station/metrics tests exist.
