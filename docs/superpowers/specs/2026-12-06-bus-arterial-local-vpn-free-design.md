# Bus arterial snap without VPN (Isfahan-first)

## Goal

Station auto-placement on OSM arterial roads (`trunk` / `primary` / `secondary`) must work **without VPN**. Overpass mirrors are often unreachable on the user network; public OSRM already works.

Scope **C**: Isfahan metro demo first (اصفهان + خمینی‌شهر / نجف‌آباد / شاهین‌شهر / فلاورجان / مبارکه / زرین‌شهر); expandable later via the same pipeline for other cities.

## Approach (approved)

**Local arterial GeoJSON** as the primary source. Optional Overpass remains a secondary enrichment when the network allows. OSRM `/nearest` stays the last fallback (`on_arterial=false`).

## Data

- Path: `apps/api/data/arterials/isfahan.geojson`
- Content: LineString (or MultiLineString) features for arterial highways covering the bus demo footprint.
- Suggested bbox (approx.): south≈32.30, west≈51.30, north≈32.90, east≈51.85.
- Optional env override: `ARTERIAL_GEOJSON` → absolute or API-relative path to an alternate GeoJSON.

## Snap behavior (`arterial.py`)

1. Load GeoJSON once (process cache). If missing/empty → skip local step.
2. Project query point onto all segments; pick nearest within `SEARCH_RADIUS_M` (900 m).
3. If hit → return point (`on_arterial=true` at caller).
4. Else try Overpass mirrors (unchanged, best-effort, no VPN assumed).
5. Else return `None` → `bus_optimize` uses OSRM nearest / raw lat-lng (`on_arterial=false`).

No API or UI contract changes: existing `on_arterial` / `stations_on_arterial` / map labels stay.

## Build script

- `scripts/build_arterials_isfahan.py` (+ thin `.cmd` if needed for Windows):
  - Query Overpass (or OSM extract) for highway∈{trunk,primary,secondary} in the Isfahan bbox.
  - Write/replace `isfahan.geojson`.
  - Intended to run **once** on a machine that can reach Overpass (or from a checked-in extract); end users do not need this for Optimize.
- A committed `isfahan.geojson` ships with the repo so Optimize works offline w.r.t. Overpass.

## Expansion (later)

- Same script with a new bbox / output filename (e.g. `tehran.geojson`).
- Point `ARTERIAL_GEOJSON` at that file, or load multiple files from `data/arterials/` by coverage.

## Tests

- Unit: synthetic LineString GeoJSON → snap lands on segment and within radius.
- Unit: point far from all lines → `None`.
- Unit / optimize stub: missing local file + Overpass down → OSRM path, `on_arterial=false`.
- No live Overpass required in CI.

## Docs

- `.env.example`: `ARTERIAL_GEOJSON` comment; note Overpass optional / VPN not required when local file present.
- Short README note under bus optimize: main-street snap uses local arterials for Isfahan.

## Out of scope

- Self-hosted Overpass / full Iran PBF in-repo.
- Changing station count, routing shape, or drag-edit UX.
- Guaranteeing arterial class outside the shipped GeoJSON coverage.
