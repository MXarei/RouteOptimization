"""Domain geometry tests."""

from app.domain.geometry import ROAD_FACTOR, approximate_road_m, haversine_m


def test_haversine_zero():
    assert haversine_m(35.6892, 51.3890, 35.6892, 51.3890) == 0.0


def test_haversine_tehran_short_hop():
    # ~1.1 km north of Azadi-ish center
    d = haversine_m(35.6892, 51.3890, 35.6992, 51.3890)
    assert 1000 < d < 1300


def test_approximate_scales_haversine():
    a = haversine_m(35.7, 51.4, 35.71, 51.41)
    b = approximate_road_m(35.7, 51.4, 35.71, 51.41)
    assert abs(b - a * ROAD_FACTOR) < 1e-6
