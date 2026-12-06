"""Locked bus plan: stations do not shuffle."""

import pytest

from app.domain.bus_plan import apply_locked_plan
from app.models import BusStation, LatLng, NamedPoint


def _st(i, bus, lat, lng, pax=None):
    return BusStation(
        id=f"s{i}",
        lat=lat,
        lng=lng,
        passenger_ids=pax or [],
        bus_id=bus,
        on_arterial=True,
        landmark_kind="four_way",
    )


async def _snap_identity(lat, lng):
    return LatLng(lat=lat, lng=lng), "arterial"


@pytest.mark.asyncio
async def test_second_solve_keeps_coordinates_when_pax_shift_small():
    locked = [_st(1, "b1", 32.7022, 51.6491, ["p1"])]
    buses = [NamedPoint(id="b1", lat=32.70, lng=51.65)]
    pax = [NamedPoint(id="p1", lat=32.7024, lng=51.6493)]
    dest = LatLng(lat=33.05, lng=51.50)
    out = await apply_locked_plan(buses, pax, locked, dest, snap_fn=_snap_identity)
    assert out.stations[0].id == "s1"
    assert out.stations[0].lat == pytest.approx(32.7022)
    assert out.stations[0].lng == pytest.approx(51.6491)
    assert out.added_ids == []
    assert "p1" in out.stations[0].passenger_ids


@pytest.mark.asyncio
async def test_far_passenger_adds_station_without_moving_old():
    locked = [_st(1, "b1", 32.7022, 51.6491, ["p1"])]
    buses = [NamedPoint(id="b1", lat=32.70, lng=51.65)]
    pax = [
        NamedPoint(id="p1", lat=32.7023, lng=51.6492),
        NamedPoint(id="p2", lat=32.7200, lng=51.6700),
    ]
    dest = LatLng(lat=33.05, lng=51.50)
    out = await apply_locked_plan(buses, pax, locked, dest, snap_fn=_snap_identity)
    assert any(s.id == "s1" and s.lat == pytest.approx(32.7022) for s in out.stations)
    assert len(out.stations) == 2
    assert len(out.added_ids) == 1
    new = next(s for s in out.stations if s.id != "s1")
    assert new.lat == pytest.approx(32.7200)


@pytest.mark.asyncio
async def test_no_sixth_station_when_bus_already_has_five():
    locked = [
        _st(i, "b1", 32.70 + i * 0.001, 51.65, [f"a{i}"]) for i in range(1, 6)
    ]
    buses = [NamedPoint(id="b1", lat=32.70, lng=51.65)]
    pax = [NamedPoint(id=f"a{i}", lat=32.70 + i * 0.001, lng=51.65) for i in range(1, 6)]
    pax.append(NamedPoint(id="far", lat=32.74, lng=51.70))
    dest = LatLng(lat=33.05, lng=51.50)
    out = await apply_locked_plan(buses, pax, locked, dest, snap_fn=_snap_identity)
    assert len(out.stations) == 5
    assert out.added_ids == []
    assert "far" in out.far_unplaced or any(
        "far" in s.passenger_ids for s in out.stations
    )


@pytest.mark.asyncio
async def test_empty_station_kept_if_passenger_within_600m():
    locked = [_st(1, "b1", 32.7022, 51.6491, [])]
    buses = [NamedPoint(id="b1", lat=32.70, lng=51.65)]
    pax = [NamedPoint(id="p1", lat=32.7040, lng=51.6491)]
    dest = LatLng(lat=33.05, lng=51.50)
    out = await apply_locked_plan(buses, pax, locked, dest, snap_fn=_snap_identity)
    assert any(s.id == "s1" for s in out.stations)


@pytest.mark.asyncio
async def test_empty_station_removed_if_nobody_within_600m():
    locked = [
        _st(1, "b1", 32.7022, 51.6491, []),
        _st(2, "b1", 32.7100, 51.6600, ["p1"]),
    ]
    buses = [NamedPoint(id="b1", lat=32.70, lng=51.65)]
    pax = [NamedPoint(id="p1", lat=32.7100, lng=51.6600)]
    dest = LatLng(lat=33.05, lng=51.50)
    out = await apply_locked_plan(buses, pax, locked, dest, snap_fn=_snap_identity)
    ids = {s.id for s in out.stations}
    assert "s1" not in ids
    assert "s2" in ids
