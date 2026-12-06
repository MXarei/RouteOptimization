"""Bus ↔ station assignment with weighted full-path cost."""

from __future__ import annotations

import pytest

from app.domain.bus_assign import (
    _greedy,
    assign_buses_and_stations,
    assign_buses_to_clusters,
    weighted_pair_cost,
)
from app.domain.bus_cluster import PassengerCluster
from app.domain.geometry import approximate_road_m
from app.models import BUS_WEIGHT_ACCESS, BUS_WEIGHT_BUS, LatLng, NamedPoint


def test_weights_are_two_to_one():
    assert BUS_WEIGHT_ACCESS == 2.0
    assert BUS_WEIGHT_BUS == 1.0


def test_weighted_pair_cost_formula():
    # 2*10 + 1*3 + 1*4 = 27
    assert weighted_pair_cost(10.0, 3.0, 4.0) == 27.0


def test_assign_prefers_bus_closer_to_station():
    """با مقصد مشترک، پای دوم برای همه اتوبوس‌ها ثابت است؛ نزدیک‌تر به ایستگاه برنده است."""
    buses = [
        NamedPoint(id="b0", lat=32.65, lng=51.40),
        NamedPoint(id="b1", lat=32.65, lng=51.70),
    ]
    clusters = [
        PassengerCluster(
            passenger_indices=[0],
            station_lat=32.65,
            station_lng=51.68,
            station_passenger_index=0,
        )
    ]
    destination = LatLng(lat=32.65, lng=51.35)
    assignment = assign_buses_to_clusters(buses, clusters, destination)
    assert assignment == [1]


def test_assign_cost_includes_destination_leg():
    bus = NamedPoint(id="b0", lat=32.65, lng=51.67)
    station_lat, station_lng = 32.66, 51.68
    destination = LatLng(lat=33.05, lng=51.50)
    clusters = [
        PassengerCluster(
            passenger_indices=[0],
            station_lat=station_lat,
            station_lng=station_lng,
            station_passenger_index=0,
        )
    ]
    assert assign_buses_to_clusters([bus], clusters, destination) == [0]
    leg2 = approximate_road_m(station_lat, station_lng, destination.lat, destination.lng)
    assert leg2 > 0


def test_greedy_assigns_unique_buses():
    cost = [[5, 9], [6, 1]]
    assert _greedy(cost) == [0, 1]


def test_assign_empty_clusters():
    buses = [NamedPoint(id="b0", lat=32.65, lng=51.67)]
    assert assign_buses_to_clusters(buses, [], LatLng(lat=33.0, lng=51.5)) == []


@pytest.mark.asyncio
async def test_joint_assign_prefers_station_good_for_passengers():
    """با وزن ۲ روی دسترسی، ایستگاه نزدیک مسافرها بر ایستگاه نزدیک اتوبوس ولی دور از مسافر می‌چربد."""
    buses = [NamedPoint(id="b0", lat=32.80, lng=51.80)]
    # مسافرها حول 32.65
    passengers = [
        NamedPoint(id="p0", lat=32.650, lng=51.670),
        NamedPoint(id="p1", lat=32.651, lng=51.671),
    ]
    clusters = [
        PassengerCluster(
            passenger_indices=[0, 1],
            station_lat=32.650,
            station_lng=51.670,
            station_passenger_index=0,
        )
    ]
    destination = LatLng(lat=33.05, lng=51.50)

    async def dist(a: LatLng, b: LatLng) -> float:
        return approximate_road_m(a.lat, a.lng, b.lat, b.lng)

    async def snap(lat: float, lng: float):
        # دو کاندید ممکن است؛ snap هویت
        return LatLng(lat=lat, lng=lng)

    async def prefetch(pairs):
        out = {}
        for a, b in pairs:
            d = await dist(a, b)
            key = (round(a.lat, 6), round(a.lng, 6), round(b.lat, 6), round(b.lng, 6))
            rev = (round(b.lat, 6), round(b.lng, 6), round(a.lat, 6), round(a.lng, 6))
            out[key] = d
            out[rev] = d
        return out

    result, snapped = await assign_buses_and_stations(
        buses,
        clusters,
        passengers,
        destination,
        dist_fn=dist,
        snap_fn=snap,
        prefetch_fn=prefetch,
    )
    assert len(result) == 1
    assert result[0] is not None
    assert result[0].bus_index == 0
    # ایستگاه باید نزدیک خوشه مسافر باشد نه نزدیک اتوبوسِ دور
    assert abs(result[0].station.lat - 32.65) < 0.05
    assert snapped is True
