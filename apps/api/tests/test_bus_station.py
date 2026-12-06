"""Station candidates, access scoring, OSRM snap helpers."""

from __future__ import annotations

import pytest

from app.domain.bus_cluster import (
    choose_best_station,
    score_station_access,
    station_candidates,
)
from app.models import LatLng, NamedPoint
from app.services import osrm as osrm_mod


def test_station_candidates_include_medoid_and_mean():
    pax = [
        NamedPoint(id="p0", lat=32.65, lng=51.67),
        NamedPoint(id="p1", lat=32.66, lng=51.68),
        NamedPoint(id="p2", lat=32.64, lng=51.66),
    ]
    cands = station_candidates([0, 1, 2], pax)
    assert len(cands) >= 2
    assert any(abs(c.lat - 32.65) < 0.02 for c in cands)


def test_choose_best_station_prefers_lower_access_snap():
    pax = [
        NamedPoint(id="p0", lat=32.650, lng=51.670),
        NamedPoint(id="p1", lat=32.651, lng=51.671),
    ]
    candidates = [
        LatLng(lat=32.650, lng=51.670),
        LatLng(lat=33.0, lng=52.0),
    ]
    snapped = [
        LatLng(lat=32.6501, lng=51.6701),
        LatLng(lat=33.0001, lng=52.0001),
    ]
    fallback = candidates[0]
    chosen, ok = choose_best_station(candidates, snapped, [0, 1], pax, fallback)
    assert ok is True
    assert abs(chosen.lat - 32.6501) < 1e-6


def test_choose_best_station_fallback_when_no_snap():
    pax = [NamedPoint(id="p0", lat=32.65, lng=51.67)]
    fallback = LatLng(lat=32.65, lng=51.67)
    chosen, ok = choose_best_station([fallback], [None], [0], pax, fallback)
    assert ok is False
    assert chosen == fallback


def test_score_station_access_increases_with_distance():
    pax = [
        NamedPoint(id="p0", lat=32.65, lng=51.67),
        NamedPoint(id="p1", lat=32.66, lng=51.68),
    ]
    near = LatLng(lat=32.655, lng=51.675)
    far = LatLng(lat=33.0, lng=52.0)
    assert score_station_access(near, [0, 1], pax) < score_station_access(
        far, [0, 1], pax
    )


@pytest.mark.asyncio
async def test_snap_to_road_parses_nearest(monkeypatch):
    class FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "code": "Ok",
                "waypoints": [{"location": [51.671, 32.652]}],
            }

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return None

        async def get(self, url, params=None):
            return FakeResp()

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return FakeClient()

        async def __aexit__(self, *a):
            return None

    monkeypatch.setattr(osrm_mod.httpx, "AsyncClient", FakeAsyncClient)
    pt = await osrm_mod.snap_to_road(32.65, 51.67)
    assert pt is not None
    assert abs(pt.lat - 32.652) < 1e-9
    assert abs(pt.lng - 51.671) < 1e-9


@pytest.mark.asyncio
async def test_snap_to_road_returns_none_on_error(monkeypatch):
    class BoomClient:
        async def get(self, url, params=None):
            raise RuntimeError("down")

    class BoomAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return BoomClient()

        async def __aexit__(self, *a):
            return None

    monkeypatch.setattr(osrm_mod.httpx, "AsyncClient", BoomAsyncClient)
    assert await osrm_mod.snap_to_road(32.65, 51.67) is None
