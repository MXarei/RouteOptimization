"""
pipeline اصلی Optimize:

to_work (رفت): Multi-Depot — خانه‌ها → مورچه‌خورت
to_home (برگشت): مورچه‌خورت → منزل مسافرها → منزل راننده؛ نوبت ۱۶/۱۸ جدا
"""

from __future__ import annotations

import logging
import os
import time

from app.domain.feasibility import matching_feasible
from app.domain.near import build_near_constraints, near_k_candidates
from app.models import (
    DepartHour,
    DriverRoute,
    LatLng,
    NamedPoint,
    OptimizeMetrics,
    OptimizeRequest,
    OptimizeResponse,
    RouteStop,
    filter_for_direction,
)
from app.services.osrm import fetch_routes_geometries, get_distance_matrix
from app.services.solver import CAPACITY, solve_mdvrp, solve_sdvrp_from_depot

logger = logging.getLogger(__name__)


def _node_list(
    drivers: list[NamedPoint],
    passengers: list[NamedPoint],
    destination: LatLng,
) -> list[LatLng]:
    """ترتیب نودها برای ماتریس رفت: راننده‌ها + مسافرها + مقصد."""
    nodes: list[LatLng] = [LatLng(lat=d.lat, lng=d.lng) for d in drivers]
    nodes.extend(LatLng(lat=p.lat, lng=p.lng) for p in passengers)
    nodes.append(destination)
    return nodes


def _homebound_nodes(
    depot: LatLng,
    passengers: list[NamedPoint],
    drivers: list[NamedPoint],
) -> list[LatLng]:
    """ترتیب نودها برای ماتریس برگشت: [depot] + منزل مسافرها + منزل راننده‌ها."""
    nodes: list[LatLng] = [LatLng(lat=depot.lat, lng=depot.lng)]
    nodes.extend(LatLng(lat=p.lat, lng=p.lng) for p in passengers)
    nodes.extend(LatLng(lat=d.lat, lng=d.lng) for d in drivers)
    return nodes


def _build_routes(
    drivers: list[NamedPoint],
    passengers: list[NamedPoint],
    destination: LatLng,
    solver_routes,
) -> list[DriverRoute]:
    """مسیر رفت: خانه راننده → مسافرها → مورچه‌خورت.
    خودرو بدون مسافر مسیر نمی‌گیرد (روی نقشه خاکستری می‌ماند).
    """
    out: list[DriverRoute] = []
    for sr in solver_routes:
        if not sr.passenger_indices:
            continue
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


def _build_homebound_routes(
    drivers: list[NamedPoint],
    passengers: list[NamedPoint],
    depot: LatLng,
    solver_routes,
    depart_hour: DepartHour,
) -> list[DriverRoute]:
    """مسیر برگشت: مورچه‌خورت → منزل مسافرها → پایان در منزل راننده."""
    out: list[DriverRoute] = []
    for sr in solver_routes:
        if not sr.passenger_indices:
            continue
        driver = drivers[sr.driver_index]
        pax = [passengers[i] for i in sr.passenger_indices]
        stops: list[RouteStop] = [
            RouteStop(
                kind="driver",
                id=driver.id,
                lat=depot.lat,
                lng=depot.lng,
            )
        ]
        for p in pax:
            stops.append(
                RouteStop(kind="passenger", id=p.id, lat=p.lat, lng=p.lng)
            )
        # پایان = محل زندگی راننده (نه بازگشت به مورچه‌خورت)
        stops.append(
            RouteStop(
                kind="destination",
                id=driver.id,
                lat=driver.lat,
                lng=driver.lng,
            )
        )
        straight = [LatLng(lat=s.lat, lng=s.lng) for s in stops]
        out.append(
            DriverRoute(
                driver_id=driver.id,
                passenger_ids=[p.id for p in pax],
                stops=stops,
                distance_m=sr.distance_m,
                path=straight,
                path_is_road=False,
                depart_hour=depart_hour,
            )
        )
    return out


async def _attach_road_geometries(routes: list[DriverRoute]) -> bool:
    """مسیر نمایش روی نقشه را با OSRM /route جاده‌ای می‌کند."""
    if not routes:
        return False
    stop_lists = [
        [LatLng(lat=s.lat, lng=s.lng) for s in r.stops] for r in routes
    ]
    geoms = await fetch_routes_geometries(stop_lists)
    any_road = False
    for route, geom in zip(routes, geoms, strict=True):
        if geom and len(geom) >= 2:
            route.path = geom
            route.path_is_road = True
            any_road = True
        else:
            logger.warning(
                "OSRM road geometry unavailable for driver %s h=%s",
                route.driver_id,
                route.depart_hour,
            )
    return any_road


_QUALITY_WALL_SEC: dict[str, int] = {
    "fast": 30,
    "balanced": 75,
    "precise": 180,
    "ultra": int(os.getenv("ULTRA_SOLVER_TIME_SEC", str(30 * 60))),
}


def _solver_time_budget(n_d: int, quality: str = "balanced") -> int:
    wall = _QUALITY_WALL_SEC.get(quality, _QUALITY_WALL_SEC["balanced"])
    if quality == "ultra":
        return max(60, wall)
    env_base = os.getenv("SOLVER_TIME_LIMIT_SEC")
    if env_base and quality == "balanced":
        base = int(env_base)
    else:
        if quality == "fast":
            base = 20
        elif quality == "precise":
            base = 120
        else:
            base = 45
    sized = max(base, min(wall, 15 + n_d // 2))
    return max(5, min(wall, sized))


def _k_candidates_for_quality(n_d: int, quality: str) -> list[int]:
    if quality == "ultra":
        return [n_d]
    return near_k_candidates(n_d)


def _empty_metrics(
    *,
    near_k: int,
    elapsed: float,
    source: str,
    approximate: bool,
    direction: str,
) -> OptimizeMetrics:
    return OptimizeMetrics(
        total_distance_m=0.0,
        mean_distance_m=0.0,
        max_distance_m=0.0,
        near_k_used=near_k,
        solve_time_sec=round(elapsed, 4),
        full_coverage=False,
        exactly_3_per_driver=False,
        distance_source=source,  # type: ignore[arg-type]
        approximate=approximate,
        road_geometry=False,
        direction=direction,  # type: ignore[arg-type]
    )


async def _run_to_work(req: OptimizeRequest, t0: float) -> OptimizeResponse:
    drivers = filter_for_direction(req.drivers, "to_work")
    passengers = filter_for_direction(req.passengers, "to_work")
    destination = req.destination
    n_d = len(drivers)
    quality = req.quality or "balanced"
    wall_budget = _QUALITY_WALL_SEC.get(quality, _QUALITY_WALL_SEC["balanced"])

    nodes = _node_list(drivers, passengers, destination)
    matrix = await get_distance_matrix(nodes)

    last_k = n_d
    for k in _k_candidates_for_quality(n_d, quality):
        elapsed = time.perf_counter() - t0
        remaining = wall_budget - elapsed
        if remaining < 5:
            break

        near = build_near_constraints(drivers, passengers, k)
        last_k = near.k_used
        if not matching_feasible(near, capacity=CAPACITY):
            continue

        per_attempt = min(_solver_time_budget(n_d, quality), int(remaining))
        result = solve_mdvrp(
            drivers=drivers,
            passengers=passengers,
            destination=destination,
            distance_m=matrix.distances_m,
            near=near,
            time_limit_sec=per_attempt,
        )
        if result.status != "ok":
            continue

        routes = _build_routes(drivers, passengers, destination, result.routes)
        active = [r for r in routes if r.passenger_ids]
        if not active:
            continue

        road_geometry = await _attach_road_geometries(active)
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
                direction="to_work",
            ),
            status="ok",
        )

    elapsed = time.perf_counter() - t0
    return OptimizeResponse(
        routes=[],
        metrics=_empty_metrics(
            near_k=last_k,
            elapsed=elapsed,
            source=matrix.source,
            approximate=matrix.approximate,
            direction="to_work",
        ),
        status="infeasible",
        message="No feasible assignment under near constraints and capacity",
    )


async def _solve_homebound_hour(
    drivers: list[NamedPoint],
    passengers: list[NamedPoint],
    depot: LatLng,
    depart_hour: DepartHour,
    time_limit_sec: int,
) -> tuple[list[DriverRoute], str, bool] | None:
    """یک نوبت ساعت ۱۶ یا ۱۸ را حل می‌کند. None = نشدنی."""
    if not passengers:
        return [], "approximate", False
    nodes = _homebound_nodes(depot, passengers, drivers)
    matrix = await get_distance_matrix(nodes)
    result = solve_sdvrp_from_depot(
        drivers=drivers,
        passengers=passengers,
        depot=depot,
        distance_m=matrix.distances_m,
        time_limit_sec=time_limit_sec,
    )
    if result.status != "ok":
        logger.info("to_home hour=%s infeasible", depart_hour)
        return None
    routes = _build_homebound_routes(
        drivers, passengers, depot, result.routes, depart_hour
    )
    return routes, matrix.source, matrix.approximate


async def _run_to_home(req: OptimizeRequest, t0: float) -> OptimizeResponse:
    """
    برگشت از مورچه‌خورت به منزل‌ها.
    دو حل جدا: هر نوبت فقط راننده‌ها و مسافرهای همان ساعت (۱۶ یا ۱۸).
    """
    depot = req.destination  # مبدأ مشترک = مورچه‌خورت
    quality = req.quality or "balanced"
    wall_budget = _QUALITY_WALL_SEC.get(quality, _QUALITY_WALL_SEC["balanced"])
    drivers = filter_for_direction(req.drivers, "to_home")
    passengers = filter_for_direction(req.passengers, "to_home")
    n_d = len(drivers)

    pax_by_hour: dict[DepartHour, list[NamedPoint]] = {16: [], 18: []}
    drv_by_hour: dict[DepartHour, list[NamedPoint]] = {16: [], 18: []}
    for p in passengers:
        if p.depart_hour in (16, 18):
            pax_by_hour[p.depart_hour].append(p)  # type: ignore[index]
    for d in drivers:
        if d.depart_hour in (16, 18):
            drv_by_hour[d.depart_hour].append(d)  # type: ignore[index]

    all_routes: list[DriverRoute] = []
    sources: list[str] = []
    approx_flags: list[bool] = []

    hours_with_pax = [h for h in (16, 18) if pax_by_hour[h]]
    if not hours_with_pax:
        elapsed = time.perf_counter() - t0
        return OptimizeResponse(
            routes=[],
            metrics=_empty_metrics(
                near_k=n_d,
                elapsed=elapsed,
                source="approximate",
                approximate=True,
                direction="to_home",
            ),
            status="infeasible",
            message="No passengers with depart_hour 16 or 18",
        )

    # بودجه زمان را بین دو نوبت تقسیم کن
    per_hour_budget = max(10, wall_budget // max(1, len(hours_with_pax)))

    for hour in hours_with_pax:
        hour_drivers = drv_by_hour[hour]
        hour_pax = pax_by_hour[hour]
        if not hour_drivers:
            elapsed = time.perf_counter() - t0
            return OptimizeResponse(
                routes=[],
                metrics=_empty_metrics(
                    near_k=n_d,
                    elapsed=elapsed,
                    source="approximate",
                    approximate=True,
                    direction="to_home",
                ),
                status="infeasible",
                message=f"No drivers with depart_hour={hour} for {len(hour_pax)} passengers",
            )

        elapsed = time.perf_counter() - t0
        remaining = wall_budget - elapsed
        if remaining < 5:
            return OptimizeResponse(
                routes=[],
                metrics=_empty_metrics(
                    near_k=n_d,
                    elapsed=elapsed,
                    source=sources[0] if sources else "approximate",
                    approximate=True,
                    direction="to_home",
                ),
                status="infeasible",
                message=f"Time budget exhausted before hour {hour}",
            )

        limit = min(
            _solver_time_budget(len(hour_drivers), quality),
            per_hour_budget,
            int(remaining),
        )
        solved = await _solve_homebound_hour(
            hour_drivers, hour_pax, depot, hour, limit  # type: ignore[arg-type]
        )
        if solved is None:
            elapsed = time.perf_counter() - t0
            return OptimizeResponse(
                routes=[],
                metrics=_empty_metrics(
                    near_k=n_d,
                    elapsed=elapsed,
                    source="osrm",
                    approximate=False,
                    direction="to_home",
                ),
                status="infeasible",
                message=f"No feasible homebound routes for hour {hour}",
            )
        routes, source, approx = solved
        all_routes.extend(routes)
        sources.append(source)
        approx_flags.append(approx)

    if not all_routes:
        elapsed = time.perf_counter() - t0
        return OptimizeResponse(
            routes=[],
            metrics=_empty_metrics(
                near_k=n_d,
                elapsed=elapsed,
                source="approximate",
                approximate=True,
                direction="to_home",
            ),
            status="infeasible",
            message="No homebound routes produced",
        )

    road_geometry = await _attach_road_geometries(all_routes)
    distances = [r.distance_m for r in all_routes]
    elapsed = time.perf_counter() - t0
    covered = {pid for r in all_routes for pid in r.passenger_ids}
    full_coverage = covered == {p.id for p in passengers}
    within_cap = all(len(r.passenger_ids) <= CAPACITY for r in all_routes)
    exactly_3 = all(len(r.passenger_ids) == CAPACITY for r in all_routes)
    source = "osrm" if sources and all(s == "osrm" for s in sources) else (
        sources[0] if sources else "approximate"
    )
    approximate = any(approx_flags) if approx_flags else True

    return OptimizeResponse(
        routes=all_routes,
        metrics=OptimizeMetrics(
            total_distance_m=sum(distances),
            mean_distance_m=sum(distances) / len(distances),
            max_distance_m=max(distances),
            near_k_used=n_d,
            solve_time_sec=round(elapsed, 4),
            full_coverage=full_coverage and within_cap,
            exactly_3_per_driver=exactly_3,
            distance_source=source,  # type: ignore[arg-type]
            approximate=approximate,
            road_geometry=road_geometry,
            direction="to_home",
        ),
        status="ok",
    )


async def run_optimize(req: OptimizeRequest) -> OptimizeResponse:
    t0 = time.perf_counter()
    direction = getattr(req, "direction", None) or "to_work"
    if direction == "to_home":
        logger.info("Optimize direction=to_home (Morcheh → homes, hours 16/18)")
        return await _run_to_home(req, t0)
    return await _run_to_work(req, t0)
