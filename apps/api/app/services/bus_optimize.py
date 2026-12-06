"""
pipeline بهینه‌سازی اتوبوس (اولویت دقت، وزن ۲:۱):

1) چک ظرفیت ناوگان
2) خوشه‌بندی مسافر (سقف ۴۴)
3) تخصیص همزمان اتوبوس+ایستگاه:
   cost = 2×Σ(مسافر→ایستگاه) + 1×(اتوبوس→ایستگاه) + 1×(ایستگاه→مقصد)
   فاصله ترجیحاً OSRM
4) مسیر: مبدأ اتوبوس → ایستگاه → مقصد (+ هندسه OSRM و متریک صادقانه)
"""

from __future__ import annotations

import logging
import math
import time

from app.domain.bus_assign import assign_buses_and_stations
from app.domain.bus_cluster import cluster_passengers
from app.domain.geometry import approximate_road_m, path_length_haversine_m
from app.models import (
    BUS_CAPACITY,
    BusOptimizeMetrics,
    BusOptimizeRequest,
    BusOptimizeResponse,
    BusStation,
    DriverRoute,
    LatLng,
    RouteStop,
)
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

    dist_cache: dict[tuple[float, float, float, float], float] = {}

    async def dist_fn(a: LatLng, b: LatLng) -> float:
        return await _cached_road_m(a, b, dist_cache)

    async def snap_fn(lat: float, lng: float) -> LatLng | None:
        return await osrm_svc.snap_to_road(lat, lng)

    async def prefetch_fn(
        pairs: list[tuple[LatLng, LatLng]],
    ) -> dict[tuple[float, float, float, float], float]:
        warmed = await osrm_svc.prefetch_road_distances(pairs, concurrency=12)
        dist_cache.update(warmed)
        return warmed

    assignments, stations_snapped = await assign_buses_and_stations(
        buses,
        clusters,
        passengers,
        destination,
        dist_fn=dist_fn,
        snap_fn=snap_fn,
        prefetch_fn=prefetch_fn,
    )
    if any(a is None for a in assignments):
        elapsed = time.perf_counter() - t0
        return BusOptimizeResponse(
            routes=[],
            stations=[],
            metrics=_empty_metrics(elapsed),
            status="infeasible",
            message="تخصیص اتوبوس به ایستگاه ممکن نشد",
        )

    stations: list[BusStation] = []
    routes: list[DriverRoute] = []
    for c_idx, (cluster, asg) in enumerate(zip(clusters, assignments, strict=True)):
        assert asg is not None
        bus = buses[asg.bus_index]
        station = asg.station
        pax_ids = [passengers[i].id for i in cluster.passenger_indices]
        station_id = f"s{c_idx + 1}"
        stations.append(
            BusStation(
                id=station_id,
                lat=station.lat,
                lng=station.lng,
                passenger_ids=pax_ids,
                bus_id=bus.id,
            )
        )

        leg1 = await dist_fn(
            LatLng(lat=bus.lat, lng=bus.lng), station
        )
        leg2 = await dist_fn(station, destination)
        dist = leg1 + leg2
        stops = [
            RouteStop(
                kind="driver",
                id=bus.id,
                lat=bus.lat,
                lng=bus.lng,
            ),
            RouteStop(
                kind="station",
                id=station_id,
                lat=station.lat,
                lng=station.lng,
            ),
            RouteStop(
                kind="destination",
                id=None,
                lat=destination.lat,
                lng=destination.lng,
            ),
        ]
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

    road_geometry = await _attach_road_geometries(routes)
    for route in routes:
        if route.path_is_road and len(route.path) >= 2:
            route.distance_m = path_length_haversine_m(route.path)

    all_road = bool(routes) and all(r.path_is_road for r in routes)
    distances = [r.distance_m for r in routes]
    elapsed = time.perf_counter() - t0
    covered = {pid for r in routes for pid in r.passenger_ids}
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
            distance_source="osrm" if all_road else "approximate",
            approximate=not all_road,
            road_geometry=road_geometry,
            stations_snapped=stations_snapped,
        ),
        status="ok",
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
    )


async def _attach_road_geometries(routes: list[DriverRoute]) -> bool:
    if not routes:
        return False
    stop_lists = [
        [LatLng(lat=s.lat, lng=s.lng) for s in r.stops] for r in routes
    ]
    geoms = await osrm_svc.fetch_routes_geometries(stop_lists)
    any_road = False
    for route, geom in zip(routes, geoms, strict=True):
        if geom and len(geom) >= 2:
            route.path = geom
            route.path_is_road = True
            any_road = True
        else:
            logger.warning(
                "OSRM road geometry unavailable for bus %s",
                route.driver_id,
            )
    return any_road
