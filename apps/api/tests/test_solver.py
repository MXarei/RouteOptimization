"""Small OR-Tools solver smoke tests."""

from app.domain.geometry import approximate_road_m
from app.domain.near import build_near_constraints
from app.models import LatLng, NamedPoint
from app.services.solver import solve_mdvrp, solve_sdvrp_from_depot


def _matrix(points: list[LatLng]) -> list[list[float]]:
    n = len(points)
    m = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            m[i][j] = approximate_road_m(
                points[i].lat, points[i].lng, points[j].lat, points[j].lng
            )
    return m


def test_solver_one_driver_three_passengers():
    drivers = [NamedPoint(id="d1", lat=35.70, lng=51.40)]
    passengers = [
        NamedPoint(id="p1", lat=35.705, lng=51.405),
        NamedPoint(id="p2", lat=35.710, lng=51.410),
        NamedPoint(id="p3", lat=35.715, lng=51.415),
    ]
    dest = LatLng(lat=35.6892, lng=51.3890)
    nodes = [
        LatLng(lat=drivers[0].lat, lng=drivers[0].lng),
        *[LatLng(lat=p.lat, lng=p.lng) for p in passengers],
        dest,
    ]
    near = build_near_constraints(drivers, passengers, k=6)
    result = solve_mdvrp(
        drivers=drivers,
        passengers=passengers,
        destination=dest,
        distance_m=_matrix(nodes),
        near=near,
        time_limit_sec=10,
    )
    assert result.status == "ok"
    assert len(result.routes) == 1
    assert len(result.routes[0].passenger_indices) == 3
    assert sorted(result.routes[0].passenger_indices) == [0, 1, 2]


def test_solver_two_drivers():
    drivers = [
        NamedPoint(id="d1", lat=35.70, lng=51.40),
        NamedPoint(id="d2", lat=35.75, lng=51.45),
    ]
    passengers = [
        NamedPoint(id="p1", lat=35.702, lng=51.402),
        NamedPoint(id="p2", lat=35.704, lng=51.404),
        NamedPoint(id="p3", lat=35.706, lng=51.406),
        NamedPoint(id="p4", lat=35.752, lng=51.452),
        NamedPoint(id="p5", lat=35.754, lng=51.454),
        NamedPoint(id="p6", lat=35.756, lng=51.456),
    ]
    dest = LatLng(lat=35.6892, lng=51.3890)
    nodes = [
        *[LatLng(lat=d.lat, lng=d.lng) for d in drivers],
        *[LatLng(lat=p.lat, lng=p.lng) for p in passengers],
        dest,
    ]
    near = build_near_constraints(drivers, passengers, k=6)
    result = solve_mdvrp(
        drivers=drivers,
        passengers=passengers,
        destination=dest,
        distance_m=_matrix(nodes),
        near=near,
        time_limit_sec=15,
    )
    assert result.status == "ok"
    assert len(result.routes) == 2
    all_pax = sorted(i for r in result.routes for i in r.passenger_indices)
    assert all_pax == list(range(6))
    assert all(len(r.passenger_indices) == 3 for r in result.routes)


def test_solver_homebound_from_depot():
    """مسیر برگشت: مورچه‌خورت → منزل مسافرها → منزل راننده."""
    drivers = [
        NamedPoint(id="d1", lat=33.05, lng=51.50, depart_hour=16),
        NamedPoint(id="d2", lat=33.06, lng=51.51, depart_hour=16),
    ]
    passengers = [
        NamedPoint(id="p1", lat=32.66, lng=51.67, depart_hour=16),
        NamedPoint(id="p2", lat=32.65, lng=51.66, depart_hour=16),
        NamedPoint(id="p3", lat=32.64, lng=51.68, depart_hour=16),
        NamedPoint(id="p4", lat=32.70, lng=51.70, depart_hour=16),
    ]
    depot = LatLng(lat=33.0554, lng=51.5065)
    nodes = [
        depot,
        *[LatLng(lat=p.lat, lng=p.lng) for p in passengers],
        *[LatLng(lat=d.lat, lng=d.lng) for d in drivers],
    ]
    result = solve_sdvrp_from_depot(
        drivers=drivers,
        passengers=passengers,
        depot=depot,
        distance_m=_matrix(nodes),
        time_limit_sec=15,
    )
    assert result.status == "ok"
    covered = sorted(i for r in result.routes for i in r.passenger_indices)
    assert covered == list(range(4))
    assert all(len(r.passenger_indices) <= 3 for r in result.routes)
