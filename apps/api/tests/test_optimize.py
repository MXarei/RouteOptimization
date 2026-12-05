"""Optimize orchestration and API validation tests."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import LatLng, NamedPoint, OptimizeRequest
from app.services.optimize import run_optimize


@pytest.fixture
def client():
    return TestClient(app)


def test_health(client: TestClient):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_optimize_rejects_over_capacity(client: TestClient):
    """1 driver can take at most 3 passengers."""
    payload = {
        "drivers": [{"id": "d1", "lat": 35.7, "lng": 51.4}],
        "passengers": [
            {"id": "p1", "lat": 35.71, "lng": 51.41},
            {"id": "p2", "lat": 35.72, "lng": 51.42},
            {"id": "p3", "lat": 35.73, "lng": 51.43},
            {"id": "p4", "lat": 35.74, "lng": 51.44},
        ],
        "destination": {"lat": 35.6892, "lng": 51.3890},
    }
    r = client.post("/optimize", json=payload)
    assert r.status_code == 422


def test_optimize_allows_fewer_than_capacity(client: TestClient, monkeypatch):
    from app.services import osrm as osrm_mod

    async def _none(*_a, **_k):
        return None

    monkeypatch.setattr(osrm_mod, "fetch_osrm_table", _none)
    monkeypatch.setattr(osrm_mod, "fetch_osrm_route", _none)

    payload = {
        "drivers": [{"id": "d1", "lat": 35.70, "lng": 51.40}],
        "passengers": [
            {"id": "p1", "lat": 35.705, "lng": 51.405},
            {"id": "p2", "lat": 35.710, "lng": 51.410},
        ],
        "destination": {"lat": 35.6892, "lng": 51.3890},
    }
    r = client.post("/optimize", json=payload)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert len(body["routes"][0]["passenger_ids"]) == 2


@pytest.mark.asyncio
async def test_run_optimize_small(monkeypatch):
    from app.services import osrm as osrm_mod

    async def _none(*_a, **_k):
        return None

    monkeypatch.setattr(osrm_mod, "fetch_osrm_table", _none)
    monkeypatch.setattr(osrm_mod, "fetch_osrm_route", _none)

    req = OptimizeRequest(
        drivers=[NamedPoint(id="d1", lat=35.70, lng=51.40)],
        passengers=[
            NamedPoint(id="p1", lat=35.705, lng=51.405),
            NamedPoint(id="p2", lat=35.710, lng=51.410),
            NamedPoint(id="p3", lat=35.715, lng=51.415),
        ],
        destination=LatLng(lat=35.6892, lng=51.3890),
    )
    resp = await run_optimize(req)
    assert resp.status == "ok"
    assert resp.metrics.full_coverage is True
    assert resp.metrics.exactly_3_per_driver is True
    assert resp.metrics.approximate is True
    assert resp.metrics.road_geometry is False
    assert len(resp.routes) == 1
    assert len(resp.routes[0].passenger_ids) == 3


@pytest.mark.asyncio
async def test_run_optimize_attaches_road_geometry(monkeypatch):
    from app.models import LatLng as LL
    from app.services import osrm as osrm_mod

    async def _none(*_a, **_k):
        return None

    async def _fake_route(points, *_a, **_k):
        # denser fake road polyline between stops
        out = []
        for i, p in enumerate(points):
            out.append(p)
            if i + 1 < len(points):
                nxt = points[i + 1]
                out.append(
                    LL(
                        lat=(p.lat + nxt.lat) / 2,
                        lng=(p.lng + nxt.lng) / 2,
                    )
                )
        return out

    monkeypatch.setattr(osrm_mod, "fetch_osrm_table", _none)
    monkeypatch.setattr(osrm_mod, "fetch_osrm_route", _fake_route)

    req = OptimizeRequest(
        drivers=[NamedPoint(id="d1", lat=35.70, lng=51.40)],
        passengers=[
            NamedPoint(id="p1", lat=35.705, lng=51.405),
            NamedPoint(id="p2", lat=35.710, lng=51.410),
            NamedPoint(id="p3", lat=35.715, lng=51.415),
        ],
        destination=LatLng(lat=35.6892, lng=51.3890),
    )
    resp = await run_optimize(req)
    assert resp.status == "ok"
    assert resp.metrics.road_geometry is True
    assert resp.routes[0].path_is_road is True
    assert len(resp.routes[0].path) > len(resp.routes[0].stops)


def test_optimize_endpoint(client: TestClient, monkeypatch):
    from app.services import osrm as osrm_mod

    async def _none(*_a, **_k):
        return None

    monkeypatch.setattr(osrm_mod, "fetch_osrm_table", _none)
    monkeypatch.setattr(osrm_mod, "fetch_osrm_route", _none)

    payload = {
        "drivers": [{"id": "d1", "lat": 35.70, "lng": 51.40}],
        "passengers": [
            {"id": "p1", "lat": 35.705, "lng": 51.405},
            {"id": "p2", "lat": 35.710, "lng": 51.410},
            {"id": "p3", "lat": 35.715, "lng": 51.415},
        ],
        "destination": {"lat": 35.6892, "lng": 51.3890},
    }
    r = client.post("/optimize", json=payload)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["metrics"]["exactly_3_per_driver"] is True
