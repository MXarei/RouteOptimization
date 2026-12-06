"""
فاصلهٔ جغرافیایی (بدون جاده).

Haversine = فاصلهٔ خط‌صیق روی کره زمین بین دو مختصات GPS.
برای Near Assignment و fallback وقتی OSRM در دسترس نیست استفاده می‌شود.
"""

from __future__ import annotations

import math

EARTH_RADIUS_M = 6_371_000.0
# جاده معمولاً از خط صاف بلندتر است؛ 1.3 یک تقریب ساده است
ROAD_FACTOR = 1.3


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """فاصله خط‌صیق روی زمین (متر) بین دو نقطه."""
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
    """تقریب فاصله جاده‌ای ≈ Haversine × 1.3 (وقتی OSRM نباشد)."""
    return haversine_m(lat1, lng1, lat2, lng2) * ROAD_FACTOR


def path_length_haversine_m(points: list[object]) -> float:
    """مجموع Haversine روی نقاط متوالی مسیر (اشیاء با .lat/.lng)."""
    if len(points) < 2:
        return 0.0
    total = 0.0
    for i in range(len(points) - 1):
        a, b = points[i], points[i + 1]
        total += haversine_m(a.lat, a.lng, b.lat, b.lng)  # type: ignore[attr-defined]
    return total
