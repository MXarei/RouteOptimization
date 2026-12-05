"""
pipeline بهینه‌سازی اتوبوس:

1) چک ظرفیت ناوگان
2) خوشه‌بندی مسافر (سقف ۴۴) + ایستگاه medoid
3) تخصیص اتوبوس به ایستگاه (کمینه‌هزینه)
4) مسیر: مبدأ اتوبوس → ایستگاه → مقصد (+ هندسه OSRM)
"""

from __future__ import annotations

import logging
import math
import time

from app.domain.bus_assign import assign_buses_to_clusters
from app.domain.bus_cluster import cluster_passengers
from app.domain.geometry import approximate_road_m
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
from app.services.osrm import fetch_routes_geometries

logger = logging.getLogger(__name__)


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
        # ظرفیت ناوگان قبلاً چک شده؛ این حالت باید نادر باشد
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

    bus_of_cluster = assign_buses_to_clusters(buses, clusters)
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
    # اگر OSRM فاصله بهتری داد، distance را از path عوض نمی‌کنیم مگر بخواهیم —
    # فعلاً فاصله approximate مانده؛ source approximate مگر road ok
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
            distance_source="approximate",
            approximate=True,
            road_geometry=road_geometry,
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
    )


async def _attach_road_geometries(routes: list[DriverRoute]) -> bool:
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
                "OSRM road geometry unavailable for bus %s",
                route.driver_id,
            )
    return any_road
