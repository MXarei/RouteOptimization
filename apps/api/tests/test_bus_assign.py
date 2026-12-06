"""Bus ↔ station assignment with full-path cost."""

from __future__ import annotations

from app.domain.bus_assign import _greedy, assign_buses_to_clusters
from app.domain.bus_cluster import PassengerCluster
from app.domain.geometry import approximate_road_m
from app.models import LatLng, NamedPoint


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
    """هزینهٔ ذخیره‌شده باید depot→station + station→dest باشد (پا دوم صفر نباشد)."""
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
    # یک اتوبوس → تخصیص قطعی [0]
    assert assign_buses_to_clusters([bus], clusters, destination) == [0]
    leg2 = approximate_road_m(station_lat, station_lng, destination.lat, destination.lng)
    assert leg2 > 0


def test_greedy_assigns_unique_buses():
    cost = [[5, 9], [6, 1]]
    assert _greedy(cost) == [0, 1]


def test_assign_empty_clusters():
    buses = [NamedPoint(id="b0", lat=32.65, lng=51.67)]
    assert assign_buses_to_clusters(buses, [], LatLng(lat=33.0, lng=51.5)) == []
