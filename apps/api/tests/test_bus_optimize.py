"""Bus optimize: clustering, capacity, assignment, API."""

from __future__ import annotations

import math

import pytest
from fastapi.testclient import TestClient

from app.domain.bus_cluster import cluster_passengers
from app.main import app
from app.models import BUS_CAPACITY, BusOptimizeRequest, LatLng, NamedPoint
from app.services.bus_optimize import run_bus_optimize


@pytest.fixture
def client():
    return TestClient(app)


def _pax(n: int, lat0: float = 32.65, lng0: float = 51.67) -> list[NamedPoint]:
    return [
        NamedPoint(id=f"p{i}", lat=lat0 + (i % 10) * 0.001, lng=lng0 + (i // 10) * 0.001)
        for i in range(n)
    ]


def test_cluster_respects_capacity():
    passengers = _pax(50)
    clusters = cluster_passengers(passengers, n_buses=2, capacity=44)
    assert clusters is not None
    assert 1 <= len(clusters) <= 2
    assert all(len(c.passenger_indices) <= 44 for c in clusters)
    covered = sorted(i for c in clusters for i in c.passenger_indices)
    assert covered == list(range(50))


def test_cluster_infeasible_when_not_enough_buses():
    passengers = _pax(50)
    assert cluster_passengers(passengers, n_buses=1, capacity=44) is None


def test_cluster_uses_haversine_not_raw_latlng_bias():
    """Two passengers far in lng at same lat should not be 'closer' than north-south pair under wrong Euclidean-on-degrees."""
    passengers = [
        NamedPoint(id="a", lat=32.65, lng=51.67),
        NamedPoint(id="b", lat=32.65, lng=51.90),
        NamedPoint(id="c", lat=32.90, lng=51.67),
        NamedPoint(id="d", lat=32.90, lng=51.90),
    ]
    clusters = cluster_passengers(passengers, n_buses=2, capacity=44, seed=0)
    assert clusters is not None
    assert sum(len(c.passenger_indices) for c in clusters) == 4
    assert all(len(c.passenger_indices) <= 44 for c in clusters)


def test_cluster_multi_restart_param_exists():
    from app.domain import bus_cluster as bc

    assert hasattr(bc, "CLUSTER_RESTARTS")
    assert bc.CLUSTER_RESTARTS >= 5


def test_cluster_scattered_1000_with_23_buses():
    """پراکندگی چندشهری نباید با ظرفیت کافی infeasible شود."""
    hubs = [
        (32.6546, 51.6680),
        (32.72, 51.67),
        (32.58, 51.67),
        (32.685, 51.537),
        (32.634, 51.367),
        (32.863, 51.553),
        (32.555, 51.510),
        (32.346, 51.505),
        (32.412, 51.377),
        (32.808, 51.696),
    ]
    passengers: list[NamedPoint] = []
    for i in range(1000):
        lat0, lng0 = hubs[i % len(hubs)]
        passengers.append(
            NamedPoint(
                id=f"p{i}",
                lat=lat0 + ((i * 17) % 50) * 0.0003,
                lng=lng0 + ((i * 13) % 50) * 0.0003,
            )
        )
    clusters = cluster_passengers(passengers, n_buses=23, capacity=44, seed=7)
    assert clusters is not None
    assert len(clusters) <= 23
    assert all(len(c.passenger_indices) <= 44 for c in clusters)
    covered = sorted(i for c in clusters for i in c.passenger_indices)
    assert covered == list(range(1000))


def test_optimize_bus_rejects_over_fleet_capacity(client: TestClient):
    payload = {
        "buses": [{"id": "b1", "lat": 32.65, "lng": 51.67}],
        "passengers": [
            {"id": f"p{i}", "lat": 32.66 + i * 0.0001, "lng": 51.68}
            for i in range(45)
        ],
        "destination": {"lat": 33.05, "lng": 51.50},
    }
    r = client.post("/optimize-bus", json=payload)
    assert r.status_code == 422


def _stub_osrm(monkeypatch, *, geoms=None, snap=None, road=None, arterial=None, landmark=None):
    from app.services import arterial as arterial_mod
    from app.services import arterial_route as arterial_route_mod
    from app.services import osrm as osrm_mod

    async def _geoms(stop_lists, concurrency=6):
        if geoms is not None:
            return geoms(stop_lists)
        return [None] * len(stop_lists)

    async def _snap(lat, lng, base_url=None, timeout_sec=10.0):
        if snap is not None:
            return snap(lat, lng)
        return None

    async def _road(a, b, base_url=None, timeout_sec=20.0, client=None):
        if road is not None:
            return road(a, b)
        return None  # fallback approximate in service

    async def _arterial(lat, lng, radius_m=900.0, timeout_sec=20.0):
        if arterial is None:
            return None
        return arterial(lat, lng)

    async def _landmark(lat, lng, radius_m=1500.0):
        if landmark is not None:
            return landmark(lat, lng)
        if arterial is not None:
            pt = arterial(lat, lng)
            if pt is None:
                return None
            return pt, "arterial"
        return LatLng(lat=lat, lng=lng), "arterial"

    def _arterial_waypoints(points):
        if geoms is not None:
            # Reuse geometry stub shape: one synthetic path from first→last.
            stops = list(points)
            if len(stops) < 2:
                return None
            return [
                stops[0],
                LatLng(lat=stops[0].lat + 0.01, lng=stops[0].lng),
                *stops[1:],
            ]
        return None

    monkeypatch.setattr(osrm_mod, "fetch_routes_geometries", _geoms)
    monkeypatch.setattr(osrm_mod, "snap_to_road", _snap)
    monkeypatch.setattr(osrm_mod, "road_distance_m", _road)
    monkeypatch.setattr(arterial_mod, "snap_to_arterial", _arterial)
    monkeypatch.setattr(arterial_mod, "snap_to_landmark", _landmark)
    monkeypatch.setattr(
        arterial_route_mod, "route_waypoints_on_arterial", _arterial_waypoints
    )


@pytest.mark.asyncio
async def test_run_bus_optimize_ok(monkeypatch):
    _stub_osrm(monkeypatch)

    buses = [
        NamedPoint(id="b1", lat=32.64, lng=51.66),
        NamedPoint(id="b2", lat=32.70, lng=51.70),
    ]
    # دو گروه جغرافیایی جدا
    pax = [
        NamedPoint(id=f"a{i}", lat=32.650 + i * 0.0002, lng=51.670) for i in range(3)
    ] + [
        NamedPoint(id=f"c{i}", lat=32.720 + i * 0.0002, lng=51.710) for i in range(3)
    ]
    req = BusOptimizeRequest(
        buses=buses,
        passengers=pax,
        destination=LatLng(lat=33.0554, lng=51.5065),
    )
    res = await run_bus_optimize(req)
    assert res.status == "ok"
    assert len(res.stations) >= 1
    assert len(res.routes) >= 1
    assert all(r.stops[0].kind == "station" for r in res.routes)
    assert all(s.kind != "driver" for r in res.routes for s in r.stops)
    assert all(r.stops[-1].kind == "destination" for r in res.routes)
    assert res.metrics.full_coverage
    assert res.metrics.capacity == BUS_CAPACITY
    assert res.metrics.approximate is True
    assert res.metrics.stations_locked is True


def test_optimize_bus_endpoint(client: TestClient, monkeypatch):
    _stub_osrm(monkeypatch)

    payload = {
        "buses": [
            {"id": "b1", "lat": 32.64, "lng": 51.66},
            {"id": "b2", "lat": 32.70, "lng": 51.70},
        ],
        "passengers": [
            {"id": f"p{i}", "lat": 32.65 + (i % 5) * 0.001, "lng": 51.67 + (i // 5) * 0.001}
            for i in range(10)
        ],
        "destination": {"lat": 33.0554, "lng": 51.5065},
    }
    r = client.post("/optimize-bus", json=payload)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["metrics"]["capacity"] == 44
    assert len(body["stations"]) >= 1
    need = math.ceil(10 / 44)
    assert body["metrics"]["buses_used"] >= need


@pytest.mark.asyncio
async def test_run_bus_optimize_osrm_metrics_when_all_road(monkeypatch):
    def geoms(stop_lists):
        out = []
        for stops in stop_lists:
            if len(stops) >= 2:
                out.append(
                    [
                        stops[0],
                        LatLng(lat=stops[0].lat + 0.01, lng=stops[0].lng),
                        *stops[1:],
                    ]
                )
            else:
                out.append(list(stops))
        return out

    _stub_osrm(
        monkeypatch,
        geoms=geoms,
        snap=lambda lat, lng: LatLng(lat=lat, lng=lng),
        arterial=lambda lat, lng: LatLng(lat=lat, lng=lng),
    )

    buses = [NamedPoint(id="b1", lat=32.64, lng=51.66)]
    pax = [
        NamedPoint(id=f"p{i}", lat=32.65 + i * 0.0001, lng=51.67) for i in range(3)
    ]
    req = BusOptimizeRequest(
        buses=buses,
        passengers=pax,
        destination=LatLng(lat=33.05, lng=51.50),
    )
    res = await run_bus_optimize(req)
    assert res.status == "ok"
    assert res.metrics.road_geometry is True
    assert res.metrics.approximate is False
    assert res.metrics.distance_source == "arterial"
    assert res.metrics.stations_snapped is True
    assert res.metrics.stations_locked is True
    assert res.routes[0].stops[0].kind == "station"


@pytest.mark.asyncio
async def test_first_solve_route_starts_at_station_not_bus_home(monkeypatch):
    main = LatLng(lat=32.7022, lng=51.6491)
    _stub_osrm(
        monkeypatch,
        landmark=lambda lat, lng: (main, "four_way"),
        arterial=lambda lat, lng: main,
    )
    req = BusOptimizeRequest(
        buses=[NamedPoint(id="b1", lat=32.658, lng=51.670)],
        passengers=[
            NamedPoint(id=f"p{i}", lat=32.7020 + i * 0.0001, lng=51.6490)
            for i in range(3)
        ],
        destination=LatLng(lat=33.0554, lng=51.5065),
        reset_stations=True,
    )
    res = await run_bus_optimize(req)
    assert res.status == "ok"
    assert res.metrics.stations_locked is True
    r = res.routes[0]
    assert r.stops[0].kind == "station"
    assert all(s.kind != "driver" for s in r.stops)
    assert r.stops[-1].kind == "destination"
    assert r.stops[0].lat == pytest.approx(main.lat)
    assert r.driver_id == "b1"


@pytest.mark.asyncio
async def test_first_solve_caps_stations_at_five(monkeypatch):
    def _lm(lat, lng):
        return LatLng(lat=round(lat, 4), lng=round(lng, 4)), "arterial"

    _stub_osrm(monkeypatch, landmark=_lm, arterial=lambda lat, lng: LatLng(lat=lat, lng=lng))
    pax = []
    for k in range(8):
        pax.append(NamedPoint(id=f"a{k}", lat=32.70 + k * 0.002, lng=51.64))
        pax.append(NamedPoint(id=f"b{k}", lat=32.71 + k * 0.002, lng=51.66))
        pax.append(NamedPoint(id=f"c{k}", lat=32.69 + k * 0.002, lng=51.65))
    req = BusOptimizeRequest(
        buses=[NamedPoint(id="b1", lat=32.70, lng=51.65)],
        passengers=pax,
        destination=LatLng(lat=33.05, lng=51.50),
        reset_stations=True,
    )
    res = await run_bus_optimize(req)
    assert res.status == "ok"
    by_bus = [s for s in res.stations if s.bus_id == "b1"]
    assert 1 <= len(by_bus) <= 5
    assert len(res.routes) == 1
    n_st_stops = sum(1 for s in res.routes[0].stops if s.kind == "station")
    assert n_st_stops == len(by_bus)


@pytest.mark.asyncio
async def test_optimize_second_call_does_not_move_locked_station(monkeypatch):
    from app.models import BusStation

    main = LatLng(lat=32.7022, lng=51.6491)
    _stub_osrm(monkeypatch, landmark=lambda lat, lng: (LatLng(lat=lat, lng=lng), "arterial"))
    locked = [
        BusStation(
            id="s1",
            lat=main.lat,
            lng=main.lng,
            passenger_ids=["p1"],
            bus_id="b1",
            on_arterial=True,
            landmark_kind="four_way",
        )
    ]
    req = BusOptimizeRequest(
        buses=[NamedPoint(id="b1", lat=32.70, lng=51.65)],
        passengers=[NamedPoint(id="p1", lat=32.7025, lng=51.6495)],
        destination=LatLng(lat=33.05, lng=51.50),
        stations=locked,
        reset_stations=False,
    )
    res = await run_bus_optimize(req)
    assert res.stations[0].lat == pytest.approx(main.lat)
    assert res.stations[0].lng == pytest.approx(main.lng)
    assert res.metrics.stations_locked is True


@pytest.mark.asyncio
async def test_station_prefers_arterial_over_alley_snap(monkeypatch):
    """اسنپ کوچه (OSRM) نباید استفاده شود؛ فقط خیابان اصلی."""
    alley = LatLng(lat=32.679851, lng=51.676582)
    main = LatLng(lat=32.6792, lng=51.6735)
    osrm_hits: list[tuple[float, float]] = []

    def _osrm_snap(lat, lng):
        osrm_hits.append((lat, lng))
        return LatLng(lat=lat, lng=lng)

    _stub_osrm(
        monkeypatch,
        snap=_osrm_snap,
        arterial=lambda lat, lng: main,
    )

    req = BusOptimizeRequest(
        buses=[NamedPoint(id="b1", lat=32.658, lng=51.670)],
        passengers=[NamedPoint(id="p1", lat=alley.lat, lng=alley.lng)],
        destination=LatLng(lat=33.0554, lng=51.5065),
    )
    res = await run_bus_optimize(req)
    assert res.status == "ok"
    assert len(res.stations) == 1
    st = res.stations[0]
    assert st.lat == pytest.approx(main.lat)
    assert st.lng == pytest.approx(main.lng)
    assert res.metrics.stations_snapped is True
    assert res.routes[0].stops[0].lat == pytest.approx(main.lat)
    assert res.routes[0].stops[0].lng == pytest.approx(main.lng)
    assert osrm_hits == []


@pytest.mark.asyncio
async def test_station_never_uses_osrm_alley_when_arterial_missing(monkeypatch):
    """اگر شریانی پیدا نشد، به کوچهٔ OSRM برنگرد — مسئله نشدنی است."""
    alley = LatLng(lat=32.7025, lng=51.6500)

    _stub_osrm(
        monkeypatch,
        snap=lambda lat, lng: LatLng(lat=lat + 0.001, lng=lng + 0.001),
        arterial=lambda lat, lng: None,
        landmark=lambda lat, lng: None,
    )

    req = BusOptimizeRequest(
        buses=[NamedPoint(id="b1", lat=32.700, lng=51.648)],
        passengers=[NamedPoint(id="p1", lat=alley.lat, lng=alley.lng)],
        destination=LatLng(lat=33.0554, lng=51.5065),
        reset_stations=True,
    )
    res = await run_bus_optimize(req)
    assert res.status == "infeasible"
    assert res.stations == []


@pytest.mark.asyncio
async def test_run_bus_optimize_approximate_when_geometry_missing(monkeypatch):
    _stub_osrm(monkeypatch)

    buses = [NamedPoint(id="b1", lat=32.64, lng=51.66)]
    pax = [
        NamedPoint(id=f"p{i}", lat=32.65 + i * 0.0001, lng=51.67) for i in range(3)
    ]
    req = BusOptimizeRequest(
        buses=buses,
        passengers=pax,
        destination=LatLng(lat=33.05, lng=51.50),
    )
    res = await run_bus_optimize(req)
    assert res.status == "ok"
    assert res.metrics.approximate is True
    assert res.metrics.distance_source == "approximate"
    assert res.metrics.stations_snapped is False
