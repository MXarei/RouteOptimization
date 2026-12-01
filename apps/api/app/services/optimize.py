"""End-to-end optimize orchestration: near ladder → matrix → OR-Tools."""

from __future__ import annotations

import logging
import os
import time

from app.domain.feasibility import matching_feasible
from app.domain.near import build_near_constraints, near_k_candidates
from app.models import (
    DriverRoute,
    LatLng,
    NamedPoint,
    OptimizeMetrics,
    OptimizeRequest,
    OptimizeResponse,
    RouteStop,
)
from app.services.osrm import fetch_routes_geometries, get_distance_matrix
from app.services.solver import CAPACITY, solve_mdvrp

logger = logging.getLogger(__name__)


def _node_list(
    drivers: list[NamedPoint],
    passengers: list[NamedPoint],
    destination: LatLng,
) -> list[LatLng]:
    nodes: list[LatLng] = [
        LatLng(lat=d.lat, lng=d.lng) for d in drivers
    ]
    nodes.extend(LatLng(lat=p.lat, lng=p.lng) for p in passengers)
    nodes.append(destination)
    return nodes


def _build_routes(
    drivers: list[NamedPoint],
    passengers: list[NamedPoint],
    destination: LatLng,
    solver_routes,
) -> list[DriverRoute]:
    out: list[DriverRoute] = []
    for sr in solver_routes:
        driver = drivers[sr.driver_index]
        pax = [passengers[i] for i in sr.passenger_indices]
        stops: list[RouteStop] = [
            RouteStop(
                kind="driver",
                id=driver.id,
                lat=driver.lat,
                lng=driver.lng,
            )
        ]
        for p in pax:
            stops.append(
                RouteStop(kind="passenger", id=p.id, lat=p.lat, lng=p.lng)
            )
        stops.append(
            RouteStop(
                kind="destination",
                id=None,
                lat=destination.lat,
                lng=destination.lng,
            )
        )
        # Temporary straight path; replaced with OSRM road geometry below
        straight = [LatLng(lat=s.lat, lng=s.lng) for s in stops]
        out.append(
            DriverRoute(
                driver_id=driver.id,
                passenger_ids=[p.id for p in pax],
                stops=stops,
                distance_m=sr.distance_m,
                path=straight,
                path_is_road=False,
            )
        )
    return out


async def _attach_road_geometries(routes: list[DriverRoute]) -> tuple[list[DriverRoute], bool]:
    """Replace straight paths with OSRM road polylines when available."""
    stop_lists = [
        [LatLng(lat=s.lat, lng=s.lng) for s in r.stops] for r in routes
    ]
    geoms = await fetch_routes_geometries(stop_lists)
    any_road = False
    enriched: list[DriverRoute] = []
    for route, geom in zip(routes, geoms, strict=True):
        if geom and len(geom) >= 2:
            any_road = True
            enriched.append(
                route.model_copy(update={"path": geom, "path_is_road": True})
            )
        else:
            enriched.append(route)
    return enriched, any_road


async def run_optimize(req: OptimizeRequest) -> OptimizeResponse:
    """Full re-solve with near-k ladder and capacity pre-check."""
    t0 = time.perf_counter()
    drivers = req.drivers
    passengers = req.passengers
    destination = req.destination
    n_d = len(drivers)

    nodes = _node_list(drivers, passengers, destination)
    matrix = await get_distance_matrix(nodes)

    # Quality over speed: scale time with fleet size (90 drivers → ~105s)
    base_limit = int(os.getenv("SOLVER_TIME_LIMIT_SEC", "30"))
    time_limit = max(base_limit, min(180, 15 + n_d))

    last_k = n_d
    for k in near_k_candidates(n_d):
        near = build_near_constraints(drivers, passengers, k)
        last_k = near.k_used
        if not matching_feasible(near, capacity=CAPACITY):
            logger.info("Near-k=%s matching pre-check infeasible", near.k_used)
            continue

        result = solve_mdvrp(
            drivers=drivers,
            passengers=passengers,
            destination=destination,
            distance_m=matrix.distances_m,
            near=near,
            time_limit_sec=time_limit,
        )
        if result.status != "ok":
            logger.info("Near-k=%s solver infeasible", near.k_used)
            continue

        routes = _build_routes(drivers, passengers, destination, result.routes)
        active = [r for r in routes if r.passenger_ids]
        if not active:
            continue

        active, road_geometry = await _attach_road_geometries(active)

        distances = [r.distance_m for r in active]
        elapsed = time.perf_counter() - t0
        full_coverage = len({pid for r in active for pid in r.passenger_ids}) == len(
            passengers
        )
        within_cap = all(len(r.passenger_ids) <= CAPACITY for r in active)
        exactly_3 = all(len(r.passenger_ids) == CAPACITY for r in active)

        return OptimizeResponse(
            routes=active,
            metrics=OptimizeMetrics(
                total_distance_m=sum(distances),
                mean_distance_m=sum(distances) / len(distances),
                max_distance_m=max(distances),
                near_k_used=near.k_used,
                solve_time_sec=round(elapsed, 4),
                full_coverage=full_coverage and within_cap,
                exactly_3_per_driver=exactly_3,
                distance_source=matrix.source,  # type: ignore[arg-type]
                approximate=matrix.approximate,
                road_geometry=road_geometry,
            ),
            status="ok",
        )

    elapsed = time.perf_counter() - t0
    return OptimizeResponse(
        routes=[],
        metrics=OptimizeMetrics(
            total_distance_m=0.0,
            mean_distance_m=0.0,
            max_distance_m=0.0,
            near_k_used=last_k,
            solve_time_sec=round(elapsed, 4),
            full_coverage=False,
            exactly_3_per_driver=False,
            distance_source=matrix.source,  # type: ignore[arg-type]
            approximate=matrix.approximate,
            road_geometry=False,
        ),
        status="infeasible",
        message="No feasible assignment under near constraints and capacity",
    )
