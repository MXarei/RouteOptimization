"""Local arterial GeoJSON snap (no live Overpass)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import arterial as arterial_mod


@pytest.fixture(autouse=True)
def _clear_cache():
    arterial_mod.clear_arterial_cache()
    yield
    arterial_mod.clear_arterial_cache()


def test_snap_to_local_arterial_hits_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    geo = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"highway": "primary"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [
                        [51.6680, 32.6540],
                        [51.6700, 32.6540],
                    ],
                },
            }
        ],
    }
    path = tmp_path / "a.geojson"
    path.write_text(json.dumps(geo), encoding="utf-8")
    monkeypatch.setenv("ARTERIAL_GEOJSON", str(path))
    arterial_mod.clear_arterial_cache()

    pt = arterial_mod.snap_to_local_arterial(32.6545, 51.6690)
    assert pt is not None
    assert abs(pt.lat - 32.6540) < 1e-5
    assert abs(pt.lng - 51.6690) < 1e-4


def test_snap_to_local_arterial_outside_radius(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    geo = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"highway": "primary"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[51.6680, 32.6540], [51.6700, 32.6540]],
                },
            }
        ],
    }
    path = tmp_path / "a.geojson"
    path.write_text(json.dumps(geo), encoding="utf-8")
    monkeypatch.setenv("ARTERIAL_GEOJSON", str(path))
    arterial_mod.clear_arterial_cache()

    assert arterial_mod.snap_to_local_arterial(32.70, 51.70) is None


@pytest.mark.asyncio
async def test_snap_to_arterial_prefers_local(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    geo = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"highway": "trunk"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[51.66, 32.65], [51.67, 32.65]],
                },
            }
        ],
    }
    path = tmp_path / "a.geojson"
    path.write_text(json.dumps(geo), encoding="utf-8")
    monkeypatch.setenv("ARTERIAL_GEOJSON", str(path))
    arterial_mod.clear_arterial_cache()

    async def _boom(*_a, **_k):
        raise AssertionError("Overpass must not be called when local hits")

    monkeypatch.setattr(arterial_mod, "_snap_overpass", _boom)
    pt = await arterial_mod.snap_to_arterial(32.6501, 51.665)
    assert pt is not None


@pytest.mark.asyncio
async def test_snap_to_arterial_overpass_when_local_miss(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from app.models import LatLng

    path = tmp_path / "empty.geojson"
    path.write_text(
        json.dumps({"type": "FeatureCollection", "features": []}), encoding="utf-8"
    )
    monkeypatch.setenv("ARTERIAL_GEOJSON", str(path))
    arterial_mod.clear_arterial_cache()

    async def _remote(lat, lng, **_k):
        return LatLng(lat=32.651, lng=51.661)

    async def _osm_boom(*_a, **_k):
        raise AssertionError("OSM API must not run when Overpass hits")

    monkeypatch.setattr(arterial_mod, "_snap_overpass", _remote)
    monkeypatch.setattr(arterial_mod, "_snap_osm_api", _osm_boom)
    pt = await arterial_mod.snap_to_arterial(32.6501, 51.665)
    assert pt is not None
    assert abs(pt.lat - 32.651) < 1e-9


@pytest.mark.asyncio
async def test_snap_to_arterial_osm_api_when_overpass_miss(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from app.models import LatLng

    path = tmp_path / "empty.geojson"
    path.write_text(
        json.dumps({"type": "FeatureCollection", "features": []}), encoding="utf-8"
    )
    monkeypatch.setenv("ARTERIAL_GEOJSON", str(path))
    arterial_mod.clear_arterial_cache()

    async def _overpass_miss(*_a, **_k):
        return None

    async def _osm(lat, lng, **_k):
        return LatLng(lat=32.7023, lng=51.6491)

    monkeypatch.setattr(arterial_mod, "_snap_overpass", _overpass_miss)
    monkeypatch.setattr(arterial_mod, "_snap_osm_api", _osm)
    pt = await arterial_mod.snap_to_arterial(32.7025, 51.6500)
    assert pt is not None
    assert abs(pt.lat - 32.7023) < 1e-9


def test_features_from_osm_xml_keeps_secondary_and_tertiary():
    xml = """<?xml version="1.0"?>
    <osm>
      <node id="1" lat="32.7020" lon="51.6400"/>
      <node id="2" lat="32.7020" lon="51.6500"/>
      <node id="3" lat="32.7030" lon="51.6400"/>
      <node id="4" lat="32.7030" lon="51.6500"/>
      <node id="5" lat="32.7010" lon="51.6400"/>
      <node id="6" lat="32.7010" lon="51.6500"/>
      <way id="10">
        <nd ref="1"/><nd ref="2"/>
        <tag k="highway" v="secondary"/>
        <tag k="name" v="رزمندگان"/>
      </way>
      <way id="11">
        <nd ref="3"/><nd ref="4"/>
        <tag k="highway" v="residential"/>
      </way>
      <way id="12">
        <nd ref="5"/><nd ref="6"/>
        <tag k="highway" v="tertiary"/>
      </way>
    </osm>
    """
    feats = arterial_mod._features_from_osm_xml(xml)
    hws = {f["properties"]["highway"] for f in feats}
    assert hws == {"secondary", "tertiary"}
    assert any(f["properties"].get("name") == "رزمندگان" for f in feats)


def test_loads_sibling_geojson_patches(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Patches like razmandegan.geojson next to the main cache must be used."""
    art = tmp_path / "arterials"
    art.mkdir()
    main = art / "isfahan.geojson"
    main.write_text(
        json.dumps({"type": "FeatureCollection", "features": []}), encoding="utf-8"
    )
    (art / "razmandegan.geojson").write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {"highway": "secondary", "osm_id": 424914403},
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [
                                [51.6500, 32.7022],
                                [51.6520, 32.7022],
                            ],
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("ARTERIAL_GEOJSON", str(main))
    arterial_mod.clear_arterial_cache()
    pt = arterial_mod.snap_to_local_arterial(32.7025, 51.6510)
    assert pt is not None
    assert abs(pt.lat - 32.7022) < 1e-5


def test_merge_features_into_local_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    path = tmp_path / "cache.geojson"
    monkeypatch.setenv("ARTERIAL_GEOJSON", str(path))
    arterial_mod.clear_arterial_cache()

    n = arterial_mod.merge_features_into_local_cache(
        [
            {
                "type": "Feature",
                "properties": {"highway": "primary", "osm_id": 1},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[51.66, 32.65], [51.67, 32.65]],
                },
            }
        ]
    )
    assert n == 1
    assert path.is_file()
    pt = arterial_mod.snap_to_local_arterial(32.6501, 51.665)
    assert pt is not None
