"""
pipeline بهینه‌سازی اتوبوس:

بار اول: خوشه → تا ۵ ایستگاه روی خیابان اصلی → مسیر S1…→مقصد
دفعات بعد: ایستگاه‌های قفل؛ فقط تخصیص / اضافه / حذف طبق قوانین
"""

from __future__ import annotations

import logging
import math
import time
from dataclasses import replace

from app.domain.bus_assign import assign_buses_to_clusters
from app.domain.bus_cluster import PassengerCluster, cluster_passengers
from app.domain.bus_plan import apply_locked_plan
from app.domain.bus_stations import (
    assign_passengers_to_nearest_station,
    build_station_seeds,
    order_stations_toward_destination,
)
from app.domain.geometry import approximate_road_m, path_length_haversine_m
from app.models import (
    BUS_CAPACITY,
    BusOptimizeMetrics,
    BusOptimizeRequest,
    BusOptimizeResponse,
    BusStation,
    DriverRoute,
    LatLng,
    NamedPoint,
    RouteStop,
)
from app.services import arterial as arterial_svc
from app.services import arterial_route as arterial_route_svc
from app.services import osrm as osrm_svc

logger = logging.getLogger(__name__)


def _cache_key(a: LatLng, b: LatLng) -> tuple[float, float, float, float]:
    return (round(a.lat, 6), round(a.lng, 6), round(b.lat, 6), round(b.lng, 6))


async def _cached_road_m(
    a: LatLng,
    b: LatLng,
    cache: dict[tuple[float, float, float, float], float],
) -> float:
    key = _cache_key(a, b)
    if key in cache:
        return cache[key]
    rev = _cache_key(b, a)
    if rev in cache:
        cache[key] = cache[rev]
        return cache[key]
    road = await osrm_svc.road_distance_m(a, b)
    if road is None:
        road = approximate_road_m(a.lat, a.lng, b.lat, b.lng)
    cache[key] = float(road)
    cache[rev] = float(road)
    return float(road)


async def run_bus_optimize(req: BusOptimizeRequest) -> BusOptimizeResponse:
    t0 = time.perf_counter()
    buses = req.buses
    passengers = req.passengers
    destination = req.destination
    n_b = len(buses)
    n_p = len(passengers)
    need = math.ceil(n_p / BUS_CAPACITY) if n_p else 0

    if n_p > BUS_CAPACITY * n_b:
        elapsed = time.perf_counter() - t0
        return BusOptimizeResponse(
            routes=[],
            stations=[],
            metrics=_empty_metrics(elapsed),
            status="infeasible",
            message=(
                f"{n_p} مسافر با {n_b} اتوبوس جا نمی‌شود؛ "
                f"حداقل {need} اتوبوس لازم است (ظرفیت {BUS_CAPACITY})."
            ),
        )

    dist_cache: dict[tuple[float, float, float, float], float] = {}

    async def dist_fn(a: LatLng, b: LatLng) -> float:
        return await _cached_road_m(a, b, dist_cache)

    async def snap_landmark(lat: float, lng: float) -> tuple[LatLng, str] | None:
        return await arterial_svc.snap_to_landmark(lat, lng)

    use_locked = bool(req.stations) and not req.reset_stations
    if use_locked:
        update = await apply_locked_plan(
            buses, passengers, req.stations, destination, snap_fn=snap_landmark
        )
        if not update.stations:
            elapsed = time.perf_counter() - t0
            return BusOptimizeResponse(
                routes=[],
                stations=[],
                metrics=_empty_metrics(elapsed),
                status="infeasible",
                message="ایستگاه قفل‌شده‌ای برای ساخت مسیر نماند.",
            )
        stations = update.stations
        routes = await _routes_from_stations(
            buses, stations, destination, dist_fn
        )
        snapped = all(s.on_arterial for s in stations)
        message = None
        if update.far_unplaced:
            message = (
                f"{len(update.far_unplaced)} مسافر از ایستگاه موجود دورتر از ۷۰۰ متر هستند "
                "و ایستگاه جدید ساخته نشد (سقف ۵ یا خیابان اصلی نبود)."
            )
        return await _finish(
            t0,
            n_p,
            stations,
            routes,
            snapped=snapped,
            locked=True,
            message=message,
        )

    clusters = cluster_passengers(passengers, n_buses=n_b, capacity=BUS_CAPACITY)
    if clusters is None:
        elapsed = time.perf_counter() - t0
        return BusOptimizeResponse(
            routes=[],
            stations=[],
            metrics=_empty_metrics(elapsed),
            status="infeasible",
            message=(
                f"خوشه‌بندی مسافر با سقف {BUS_CAPACITY} و {n_b} اتوبوس ممکن نشد "
                f"(حداقل ریاضی: {need} اتوبوس). دوباره تلاش کنید یا اتوبوس اضافه کنید."
            ),
        )

    placed = await _first_solve_stations(
        clusters, passengers, destination, snap_landmark
    )
    if placed is None:
        elapsed = time.perf_counter() - t0
        return BusOptimizeResponse(
            routes=[],
            stations=[],
            metrics=_empty_metrics(elapsed),
            status="infeasible",
            message="ایستگاه روی خیابان اصلی پیدا نشد",
        )

    bind_clusters: list[PassengerCluster] = []
    cluster_station_lists: list[list[tuple[LatLng, str, list[int]]]] = []
    for cluster, st_list in placed:
        if not st_list:
            elapsed = time.perf_counter() - t0
            return BusOptimizeResponse(
                routes=[],
                stations=[],
                metrics=_empty_metrics(elapsed),
                status="infeasible",
                message="ایستگاه روی خیابان اصلی پیدا نشد",
            )
        first = st_list[0][0]
        bind_clusters.append(
            replace(cluster, station_lat=first.lat, station_lng=first.lng)
        )
        cluster_station_lists.append(st_list)

    bus_of = assign_buses_to_clusters(buses, bind_clusters, destination)
    if any(b is None for b in bus_of):
        elapsed = time.perf_counter() - t0
        return BusOptimizeResponse(
            routes=[],
            stations=[],
            metrics=_empty_metrics(elapsed),
            status="infeasible",
            message="تخصیص اتوبوس به ایستگاه ممکن نشد",
        )

    stations: list[BusStation] = []
    n = 0
    for c_idx, st_list in enumerate(cluster_station_lists):
        b_idx = bus_of[c_idx]
        assert b_idx is not None
        bus = buses[b_idx]
        for pt, kind, idxs in st_list:
            n += 1
            stations.append(
                BusStation(
                    id=f"s{n}",
                    lat=pt.lat,
                    lng=pt.lng,
                    passenger_ids=[passengers[i].id for i in idxs],
                    bus_id=bus.id,
                    on_arterial=True,
                    landmark_kind=kind,  # type: ignore[arg-type]
                )
            )

    routes = await _routes_from_stations(buses, stations, destination, dist_fn)
    snapped = all(s.on_arterial for s in stations)
    return await _finish(
        t0, n_p, stations, routes, snapped=snapped, locked=True, message=None
    )


async def _first_solve_stations(
    clusters: list[PassengerCluster],
    passengers: list[NamedPoint],
    destination: LatLng,
    snap_fn,
) -> list[tuple[PassengerCluster, list[tuple[LatLng, str, list[int]]]]] | None:
    out: list[tuple[PassengerCluster, list[tuple[LatLng, str, list[int]]]]] = []
    any_ok = False
    for cluster in clusters:
        seeds = build_station_seeds(cluster.passenger_indices, passengers)
        snapped: list[tuple[LatLng, str]] = []
        for seed in seeds:
            hit = await snap_fn(seed.lat, seed.lng)
            if hit is None:
                continue
            pt, kind = hit
            key = (round(pt.lat, 7), round(pt.lng, 7))
            if any(
                (round(s.lat, 7), round(s.lng, 7)) == key for s, _k in snapped
            ):
                continue
            snapped.append((pt, kind))
        if not snapped:
            out.append((cluster, []))
            continue
        pts = [p for p, _ in snapped]
        groups = assign_passengers_to_nearest_station(
            cluster.passenger_indices, passengers, pts
        )
        kept_pts: list[LatLng] = []
        kept_kinds: list[str] = []
        kept_groups: list[list[int]] = []
        for pt, kind, grp in zip(pts, [k for _p, k in snapped], groups, strict=True):
            if not grp:
                continue
            kept_pts.append(pt)
            kept_kinds.append(kind)
            kept_groups.append(grp)
        if not kept_pts:
            out.append((cluster, []))
            continue
        order = order_stations_toward_destination(kept_pts, destination)
        ordered = [
            (kept_pts[i], kept_kinds[i], kept_groups[i]) for i in order
        ]
        any_ok = True
        out.append((cluster, ordered))
    if not any_ok:
        return None
    return out


async def _routes_from_stations(
    buses: list[NamedPoint],
    stations: list[BusStation],
    destination: LatLng,
    dist_fn,
) -> list[DriverRoute]:
    by_bus: dict[str, list[BusStation]] = {}
    for s in stations:
        if s.bus_id:
            by_bus.setdefault(s.bus_id, []).append(s)
    bus_by_id = {b.id: b for b in buses}
    routes: list[DriverRoute] = []
    for bid, sts in by_bus.items():
        bus = bus_by_id.get(bid)
        if bus is None:
            continue
        pts = [LatLng(lat=s.lat, lng=s.lng) for s in sts]
        order = order_stations_toward_destination(pts, destination)
        ordered = [sts[i] for i in order]
        pax_ids = [pid for s in ordered for pid in s.passenger_ids]
        stops = [
            RouteStop(kind="station", id=s.id, lat=s.lat, lng=s.lng)
            for s in ordered
        ]
        stops.append(
            RouteStop(
                kind="destination",
                id=None,
                lat=destination.lat,
                lng=destination.lng,
            )
        )
        dist = 0.0
        prev: LatLng | None = None
        for st in stops:
            cur = LatLng(lat=st.lat, lng=st.lng)
            if prev is not None:
                dist += await dist_fn(prev, cur)
            prev = cur
        path = [LatLng(lat=s.lat, lng=s.lng) for s in stops]
        routes.append(
            DriverRoute(
                driver_id=bus.id,
                passenger_ids=pax_ids,
                stops=stops,
                distance_m=dist,
                path=path,
                path_is_road=False,
            )
        )
    return routes


async def _finish(
    t0: float,
    n_p: int,
    stations: list[BusStation],
    routes: list[DriverRoute],
    *,
    snapped: bool,
    locked: bool,
    message: str | None,
) -> BusOptimizeResponse:
    road_geometry, path_warn = _attach_arterial_geometries(routes)
    for route in routes:
        if route.path_is_road and len(route.path) >= 2:
            route.distance_m = path_length_haversine_m(route.path)
    all_road = bool(routes) and all(r.path_is_road for r in routes)
    distances = [r.distance_m for r in routes]
    elapsed = time.perf_counter() - t0
    covered = {pid for r in routes for pid in r.passenger_ids}
    msgs = [m for m in (message, path_warn) if m]
    return BusOptimizeResponse(
        routes=routes,
        stations=stations,
        metrics=BusOptimizeMetrics(
            total_distance_m=sum(distances),
            mean_distance_m=sum(distances) / len(distances) if distances else 0.0,
            max_distance_m=max(distances) if distances else 0.0,
            station_count=len(stations),
            buses_used=len(routes),
            solve_time_sec=round(elapsed, 4),
            full_coverage=len(covered) == n_p,
            capacity=BUS_CAPACITY,
            distance_source="arterial" if all_road else "approximate",
            approximate=not all_road,
            road_geometry=road_geometry,
            stations_snapped=snapped,
            stations_locked=locked,
        ),
        status="ok",
        message=" ".join(msgs) if msgs else None,
    )


def _empty_metrics(elapsed: float) -> BusOptimizeMetrics:
    return BusOptimizeMetrics(
        total_distance_m=0.0,
        mean_distance_m=0.0,
        max_distance_m=0.0,
        station_count=0,
        buses_used=0,
        solve_time_sec=round(elapsed, 4),
        full_coverage=False,
        capacity=BUS_CAPACITY,
        distance_source="approximate",
        approximate=True,
        road_geometry=False,
        stations_snapped=False,
        stations_locked=False,
    )


def _attach_arterial_geometries(
    routes: list[DriverRoute],
) -> tuple[bool, str | None]:
    """Build polylines on main streets only — never alley OSRM shortcuts."""
    if not routes:
        return False, None
    any_road = False
    failed: list[str] = []
    for route in routes:
        stops = [LatLng(lat=s.lat, lng=s.lng) for s in route.stops]
        geom = arterial_route_svc.route_waypoints_on_arterial(stops)
        if geom and len(geom) >= 2:
            route.path = geom
            route.path_is_road = True
            any_road = True
        else:
            route.path = stops
            route.path_is_road = False
            failed.append(route.driver_id)
            logger.warning(
                "Arterial path unavailable for bus %s (no alley fallback)",
                route.driver_id,
            )
    warn = None
    if failed:
        warn = (
            f"مسیر {len(failed)} اتوبوس فقط روی خیابان اصلی وصل نشد "
            f"({', '.join(failed[:8])}{'…' if len(failed) > 8 else ''})؛ "
            "از کوچه استفاده نشد."
        )
    return any_road, warn
