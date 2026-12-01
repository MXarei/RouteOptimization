"""Haversine geometry helpers."""

from __future__ import annotations

import math

EARTH_RADIUS_M = 6_371_000.0
ROAD_FACTOR = 1.3


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in meters between two WGS84 points."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return EARTH_RADIUS_M * c


def approximate_road_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Haversine scaled by ROAD_FACTOR as a coarse road-distance proxy."""
    return haversine_m(lat1, lng1, lat2, lng2) * ROAD_FACTOR
