# Bus plan: multi-station, locked locations, landmark snap

**Date:** 2026-12-06  
**Status:** Approved (brainstorming)

This spec **supersedes** `2026-12-06-bus-multi-station-arterial-design.md` where they conflict (route start, station lock, OSRM-nearest fallback, highway classes). Older arterial-cache specs remain for *how* local GeoJSON is loaded; this spec defines *when* stations may move and *where* they may sit.

## Goal

Bus routes start at the first pickup station (not the bus home). Each bus may serve up to five nearby stations. The first Optimize builds and **stores** a plan. Later Optimizes reuse those station coordinates. Adding or removing passengers must not shuffle stations; only assignment, route geometry, and rare add/remove of a station are allowed. Stations sit on urban main streets (yellow map roads), preferring roundabouts, 4-way junctions, traffic lights, or well-known easy-access places — never alleys, never motorways.

## Decisions (locked)

| Topic | Choice |
|-------|--------|
| Station lock | Hard lock: coordinates do not move unless the user resets the plan |
| Empty station | Remove only if empty **and** no passenger remains within ~500–700 m |
| New station | Add only if a passenger is **> ~700 m** from the nearest existing station **and** that bus has fewer than 5 stations |
| Max stations / bus | 5 (not required to fill) |
| Route shape | `S1 → S2 → … → S≤5 → destination` |
| Bus home | Not a route stop (map marker for fleet only) |
| Highways | `primary` / `secondary` / `tertiary`; `trunk` only if the point is at a roundabout / 4-way / signal |
| Forbidden | `residential`, alleys, `service`, `motorway` and motorway ramps |
| Landmark preference | roundabout > 4-way junction > traffic signal > named easy-access place |
| OSRM `/nearest` | Must **not** place stations (alleys) |
| Bus path geometry | **Only** on the arterial/main-street graph. Never route through alleys/`residential`. If two stops are disconnected on that graph → no alley fallback; mark the leg/route and warn in Persian |
| OSRM `/route` | Not used for bus corridor geometry (alleys). Optional later for taxi only |
| Reset | Explicit UI action «بازنشانی ایستگاه‌ها»; ordinary Optimize is not a reset |

## Approach

**Stable plan + incremental completion** (chosen over full re-optimize and over a city-wide candidate network).

- First solve (empty plan or after reset): cluster → up to 5 landmark-snapped stations per bus → order toward destination → persist `BusPlan`.
- Later solves: reassign passengers to locked stations; add/remove stations only under the rules above; rebuild route order and **arterial-graph** geometry.
- Bus polyline between stops is shortest path on the local main-street graph (`primary`/`secondary`/`tertiary`, plus allowed `trunk`). Choice **A**: if a leg is disconnected, do **not** fall back to OSRM/alleys; leave that route without road geometry and surface a Persian warning.

## Data model

Persist with the existing bus scenario (API + local storage), not a separate product database.

`BusPlan`:

- `stations[]`: `{ id, lat, lng, bus_id, passenger_ids, on_arterial, landmark_kind }`
  - `landmark_kind`: `roundabout` \| `four_way` \| `traffic_signal` \| `named_place` \| `arterial` \| `none`
- `routes[]`: stops are station ids then destination (no `kind=driver` start)
- `locked: bool` — true after the first successful station placement

`BusStation` grows optional `on_arterial` and `landmark_kind`. Metrics keep `stations_snapped`; treat it as “all stations on allowed main-street classes”, not “OSRM nearest succeeded”.

Bus home (`buses[].lat/lng`) stays in the scenario for clustering/fleet display only.

## Pipeline

### First solve (`plan` missing, empty, or `reset=true`)

1. Capacity check (44 × buses). Cluster passengers to buses (existing capacitated clustering).
2. Per cluster, choose up to 5 seeds (existing sub-centers / k-means style). Filling to 5 is not required: use fewer when passengers are compact.
3. Snap each seed with **landmark snap** (below). Discard a seed that cannot snap to an allowed street; do not fall back to alley / OSRM nearest / raw house coordinates.
4. Assign passengers in the cluster to nearest snapped station. Drop empty seeds.
5. Order remaining stations by decreasing distance to destination (collect toward destination).
6. Build route `S1…Sn → destination`; attach OSRM geometry; save `BusPlan` with `locked=true`.

### Later solve (`locked` plan present, `reset` false)

1. Load locked stations. Do **not** recompute their coordinates. Do **not** re-cluster from scratch (that would reshuffle stations).
2. Assign every current passenger to the nearest locked station **whose bus still has spare seats** (capacity 44). If the geographically nearest station’s bus is full, use the next-nearest station with spare capacity.
3. **Add station** for a passenger only when **all** hold:
   - distance to the nearest existing station **> 700 m**
   - some bus still has **< 5** stations **and** spare seats
   - landmark snap succeeds on an allowed street
   The new station is owned by the nearest bus that has both a free station slot and spare seats (prefer the bus of the nearest existing station). Then re-order **that bus’s** stations toward destination. Other buses’ station coordinates stay put.
4. **Remove station** only when it has zero assigned passengers **and** no current passenger is within **600 m** (midpoint of the agreed 500–700 m band). Coordinates of remaining stations do not move.
5. Rebuild OSRM geometry for buses whose stop list or assignment changed.
6. Persist the updated plan (same station ids for survivors).

If a far passenger cannot get a new station (snap fail, every nearby bus already has 5 stations, or fleet is at capacity): assign them to the nearest station with a spare seat. Do not move existing stations and do not steal a station from another bus. If the fleet has no spare seat, the request is infeasible (same 44 × N rule as today).

## Landmark snap

Search radius: **1500 m** (already used for arterial search). Allowed OSM `highway`: `primary`, `secondary`, `tertiary`; `trunk` **only** together with a landmark of type roundabout / four-way / traffic_signal.

**Landmark sources** (OSM tags / geometry, local arterial GeoJSON + OSM API `/map` as today; Overpass optional):

1. `junction=roundabout` or named `place=square` / `highway=mini_roundabout`
2. Crossing of **two allowed** highways (treat as four-way when both classes are in the allowed set)
3. `highway=traffic_signals` or `crossing=traffic_signals` on an allowed way
4. Named easy-access: `public_transport=station` / `subway_entrance`, named `amenity=bus_station`, large named `leisure=park` entrance on arterial, well-known `place=neighbourhood` node only if it sits on an allowed way

Score a candidate: landmark rank (1 best) then distance from the seed. Project onto the allowed way; reject `motorway`, `motorway_link`, `residential`, `living_street`, `service`, `footway`.

If no landmark in ~400 m: snap to the nearest allowed arterial **mid-block**. Never snap to an alley.

`trunk` without a landmark in ~400 m is rejected (too highway-like). `motorway` is always rejected.

## API / UI

- `POST /optimize-bus` accepts optional `reset_stations: bool` (default `false`). When a locked plan exists in the request/scenario and `reset_stations` is false, run the later-solve path.
- Request may include existing `stations` (locked plan). If omitted and the server-side bus scenario has a locked plan, use that.
- Response routes: first stop `kind=station`. No leading `kind=driver`.
- UI: «Optimize دوباره» = later solve. Separate control «بازنشانی ایستگاه‌ها» sets `reset_stations=true`.
- Drag-drop: on drop, re-run landmark snap; if snap fails, revert to previous locked point (do not save an alley).
- Bus home markers may still render; they are not path vertices.

## Errors

- If first solve cannot snap any station for a cluster onto an allowed street: that cluster is infeasible for auto-place; return a clear Persian message; do not write alley coordinates.
- If later solve cannot add a needed station (snap fail or 5-station cap): keep assignment to nearest existing station; mention it in `message` when passengers exceed ~700 m.
- Overpass down is not fatal: local GeoJSON + OSM `/map` are enough for station snap and the arterial routing graph.
- Bus map polylines must not use general OSRM driving (alley shortcuts). Cost matrices for assignment may still use approximate/OSRM distance as a soft estimate; the **displayed and “road” path** is arterial-graph only.

## Tests

- Route stops start with `station`, never `driver`.
- Scattered cluster can produce 2–5 stations, never more than 5.
- Second optimize with passengers shifted <700 m: station lat/lng unchanged (same ids).
- Passenger >700 m from all stations, bus has <5: one new station; old stations unmoved.
- Passenger >700 m, bus already at 5: no sixth station; passenger assigned to nearest of five.
- Empty station with a passenger still within 600 m: station kept.
- Empty station with nobody within 600 m: station removed.
- Landmark snap rejects a residential way and a motorway; prefers a four-way/roundabout on secondary over a mid-block residential nearest.
- `trunk` accepted only with a nearby roundabout/four-way/signal.

## Out of scope

- City-wide precomputed station network.
- Changing taxi VRP or bus capacity 44.
- Guaranteeing OSM completeness for every named landmark in Iran.
- Automatic reassignment of a station from bus A to bus B.

## Relation to existing code

- Replace `run_bus_optimize` single-station + bus-home start with this pipeline.
- Reuse `cluster_passengers`, arterial GeoJSON, OSM API fallback from `arterial.py`.
- Stop calling `osrm.snap_to_road` for station coordinates.
- `BusPlan` lock lives in scenario payload so the next Optimize in the same UI session (and saved scenario) is stable.
