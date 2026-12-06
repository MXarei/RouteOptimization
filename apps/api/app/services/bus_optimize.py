"""
pipeline بهینه‌سازی اتوبوس:

1) چک ظرفیت ناوگان
2) خوشه‌بندی مسافر (سقف ۴۴) + ایستگاه medoid
3) snap ایستگاه روی جاده (کمینه دسترسی مسافرها)
4) تخصیص اتوبوس به ایستگاه (depot→station + station→destination)
5) مسیر: مبدأ اتوبوس → ایستگاه → مقصد (+ هندسه OSRM و متریک صادقانه)
"""

from __future__ import annotations

import logging
import math
import time

from app.domain.bus_assign import assign_buses_to_clusters
from app.domain.bus_cluster import (
    PassengerCluster,
    choose_best_station,
    cluster_passengers,
    station_candidates,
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
    RouteStop,
)
from app.services import osrm as osrm_svc

logger = logging.getLogger(__name__)


async def _finalize_stations_on_road(
    clusters: list[PassengerCluster],
    passengers: list,
) -> tuple[list[PassengerCluster], bool]:
    """هر خوشه: کاندید → OSRM nearest → بهترین دسترسی برای همه مسافرها."""
    final: list[PassengerCluster] = []
    snap_flags: list[bool] = []
    for cluster in clusters:
        idxs = cluster.passenger_indices
        cands = station_candidates(idxs, passengers)
        snaps = [await osrm_svc.snap_to_road(c.lat, c.lng) for c in cands]
        fallback = LatLng(lat=cluster.station_lat, lng=cluster.station_lng)
        station, snapped = choose_best_station(
            cands, snaps, idxs, passengers, fallback
        )
        snap_flags.append(snapped)
        final.append(
            PassengerCluster(
                passenger_indices=idxs,
                station_lat=station.lat,
                station_lng=station.lng,
                station_passenger_index=cluster.station_passenger_index,
            )
        )
    stations_snapped = all(snap_flags) if snap_flags else False
    return final, stations_snapped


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

    clusters, stations_snapped = await _finalize_stations_on_road(
        clusters, passengers
    )

    bus_of_cluster = assign_buses_to_clusters(buses, clusters, destination)
    if any(b is None for b in bus_of_cluster):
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
    for c_idx, cluster in enumerate(clusters):
        bus_idx = bus_of_cluster[c_idx]
        assert bus_idx is not None
        bus = buses[bus_idx]
        pax_ids = [passengers[i].id for i in cluster.passenger_indices]
        station_id = f"s{c_idx + 1}"
        stations.append(
            BusStation(
                id=station_id,
                lat=cluster.station_lat,
                lng=cluster.station_lng,
                passenger_ids=pax_ids,
                bus_id=bus.id,
            )
        )

        leg1 = approximate_road_m(
            bus.lat, bus.lng, cluster.station_lat, cluster.station_lng
        )
        leg2 = approximate_road_m(
            cluster.station_lat,
            cluster.station_lng,
            destination.lat,
            destination.lng,
        )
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
                lat=cluster.station_lat,
                lng=cluster.station_lng,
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
