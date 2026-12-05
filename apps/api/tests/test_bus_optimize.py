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


@pytest.mark.asyncio
async def test_run_bus_optimize_ok(monkeypatch):
    from app.services import osrm as osrm_mod

    async def _geoms(stop_lists, concurrency=6):
        return [None] * len(stop_lists)

    monkeypatch.setattr(osrm_mod, "fetch_routes_geometries", _geoms)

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
    assert len(res.routes) == len(res.stations)
    assert all(len(r.stops) == 3 for r in res.routes)
    assert all(r.stops[1].kind == "station" for r in res.routes)
    assert res.metrics.full_coverage
    assert res.metrics.capacity == BUS_CAPACITY


def test_optimize_bus_endpoint(client: TestClient, monkeypatch):
    from app.services import osrm as osrm_mod

    async def _geoms(stop_lists, concurrency=6):
        return [None] * len(stop_lists)

    monkeypatch.setattr(osrm_mod, "fetch_routes_geometries", _geoms)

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
