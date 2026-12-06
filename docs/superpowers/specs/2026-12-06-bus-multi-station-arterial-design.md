# Bus multi-station on arterial roads

**Date:** 2026-12-06  
**Status:** Approved

## Model

- Max **5 stations** per bus; capacity ≤44; filling not required.
- Route: `S1 → S2 → … → S≤5 → destination` (no bus-home start).
- Auto-place stations on OSM arterial (`trunk/primary/secondary`); user can drag to change.
- Overpass fail → OSRM nearest fallback, `on_arterial=false`.

## Pipeline

1. Cluster passengers to buses (cap 44).
2. Per cluster: up to 5 sub-centers → snap arterial → assign pax to nearest station.
3. Order stations toward destination; build route; OSRM geometry.
4. UI: draggable station markers; refresh assignment + geometry.
