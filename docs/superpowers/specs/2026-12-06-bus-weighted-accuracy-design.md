# Bus weighted accuracy objective (2:1)

**Date:** 2026-12-06  
**Status:** Approved  
**Priority:** Solution quality over speed

## Objective

```
cost = 2 × Σ road(passenger → station)
     + 1 × road(bus → station)
     + 1 × road(station → destination)
```

Distances: OSRM `/route` when available; else `Haversine × 1.3`.

## Pipeline

1. Capacitated Haversine clustering (unchanged grouping).
2. Per cluster: station candidates → OSRM `/nearest` snap (fallback medoid).
3. Joint bus+station: for each (bus, cluster) take min cost over station candidates; CP-SAT one-to-one assignment.
4. Final station = argmin station for the assigned bus.
5. Build routes; attach geometries; honest metrics flags.

## Weights

- `WEIGHT_ACCESS = 2`
- `WEIGHT_BUS = 1` (deadhead and linehaul)
