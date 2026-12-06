"""Arterial-only bus corridor routing (no alley fallback)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.models import LatLng
from app.services import arterial as arterial_mod
from app.services import arterial_route as route_mod


@pytest.fixture(autouse=True)
def _clear(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    geo = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"highway": "secondary"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [
                        [51.6400, 32.7022],
                        [51.6500, 32.7022],
                        [51.6600, 32.7022],
                    ],
                },
            },
            {
                "type": "Feature",
                "properties": {"highway": "secondary"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [
                        [51.6500, 32.7022],
                        [51.6500, 32.7122],
                    ],
                },
            },
        ],
    }
    path = tmp_path / "arterials" / "isfahan.geojson"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(geo), encoding="utf-8")
    monkeypatch.setenv("ARTERIAL_GEOJSON", str(path))
    arterial_mod.clear_arterial_cache()
    route_mod.clear_arterial_route_cache()
    yield
    arterial_mod.clear_arterial_cache()
    route_mod.clear_arterial_route_cache()


def test_route_follows_main_street_corridor():
    a = LatLng(lat=32.7023, lng=51.6410)
    b = LatLng(lat=32.7110, lng=51.6501)
    path = route_mod.route_on_arterial(a, b)
    assert path is not None
    assert len(path) >= 2
    # Should climb the north-south secondary after traveling east on EW.
    assert any(abs(p.lng - 51.6500) < 1e-3 for p in path)


def test_disconnected_returns_none_no_alley():
    # Far away — outside SNAP_RADIUS of the fixture graph.
    a = LatLng(lat=32.7023, lng=51.6410)
    b = LatLng(lat=33.05, lng=51.50)
    assert route_mod.route_on_arterial(a, b) is None


def test_waypoints_fail_if_any_leg_disconnected():
    pts = [
        LatLng(lat=32.7023, lng=51.6410),
        LatLng(lat=32.7023, lng=51.6550),
        LatLng(lat=33.05, lng=51.50),
    ]
    assert route_mod.route_waypoints_on_arterial(pts) is None
