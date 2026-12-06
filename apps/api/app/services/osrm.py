"""
OSRM = سرویس فاصله و شکل جاده

دو نقش جدا:
1) /table  → جدول فاصله بین نقاط (برای محاسبه OR-Tools)
2) /route  → شکل مسیر روی خیابان (برای نمایش روی نقشه)

اگر OSRM قطع باشد → fallback: Haversine × 1.3
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

import httpx

from app.domain.geometry import approximate_road_m
from app.models import LatLng

logger = logging.getLogger(__name__)

DEFAULT_OSRM_URL = "http://router.project-osrm.org"


def _resolve_osrm_base(base_url: str | None = None) -> str:
    """پایهٔ معتبر OSRM؛ اگر env خراب باشد (مثلاً فقط '/') به پیش‌فرض برمی‌گردد."""
    raw = (base_url or os.getenv("OSRM_URL") or DEFAULT_OSRM_URL).strip().rstrip("/")
    if not raw.startswith("http://") and not raw.startswith("https://"):
        logger.warning(
            "Invalid OSRM_URL %r — falling back to %s",
            raw or os.getenv("OSRM_URL"),
            DEFAULT_OSRM_URL,
        )
        return DEFAULT_OSRM_URL
    return raw


@dataclass
class DistanceMatrix:
    """ماتریس مربعی فاصله‌ها (متر)."""

    distances_m: list[list[float]]
    source: str  # "osrm" | "approximate"
    approximate: bool


def _coords_param(points: list[LatLng]) -> str:
    # فرمت OSRM: lng,lat ; lng,lat ; ...
    return ";".join(f"{p.lng},{p.lat}" for p in points)


async def fetch_osrm_table(
    points: list[LatLng],
    base_url: str | None = None,
    timeout_sec: float = 20.0,
) -> DistanceMatrix | None:
    """
    OSRM /table = فاصله جاده‌ای بین همه جفت‌نقطه‌ها.
    برای تابع هزینهٔ solver استفاده می‌شود.
    """
    if len(points) < 2:
        return DistanceMatrix(
            distances_m=[[0.0]],
            source="osrm",
            approximate=False,
        )

    url_base = _resolve_osrm_base(base_url)
    coords = _coords_param(points)
    url = f"{url_base}/table/v1/driving/{coords}"
    params = {"annotations": "distance"}

    try:
        async with httpx.AsyncClient(timeout=timeout_sec) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:  # noqa: BLE001 — soft fallback
        logger.warning("OSRM table failed: %s", exc)
        return None

    if data.get("code") != "Ok" or "distances" not in data:
        logger.warning("OSRM table unexpected payload: %s", data.get("code"))
        return None

    distances = data["distances"]
    n = len(points)
    if len(distances) != n or any(len(row) != n for row in distances):
        logger.warning("OSRM table size mismatch")
        return None

    # اگر خانه‌ای null بود، با تقریب پر می‌کنیم
    out: list[list[float]] = []
    for i in range(n):
        row: list[float] = []
        for j in range(n):
            val = distances[i][j]
            if val is None:
                val = approximate_road_m(
                    points[i].lat, points[i].lng, points[j].lat, points[j].lng
                )
            row.append(float(val))
        out.append(row)

    return DistanceMatrix(distances_m=out, source="osrm", approximate=False)


def build_haversine_matrix(points: list[LatLng]) -> DistanceMatrix:
    """Fallback وقتی OSRM نباشد: Haversine × 1.3."""
    import math

    import numpy as np

    n = len(points)
    if n == 0:
        return DistanceMatrix(distances_m=[], source="approximate", approximate=True)

    lats = np.array([math.radians(p.lat) for p in points], dtype=np.float64)
    lngs = np.array([math.radians(p.lng) for p in points], dtype=np.float64)
    dlat = lats[:, None] - lats[None, :]
    dlng = lngs[:, None] - lngs[None, :]
    a = (
        np.sin(dlat / 2) ** 2
        + np.cos(lats)[:, None] * np.cos(lats)[None, :] * np.sin(dlng / 2) ** 2
    )
    c = 2 * np.arctan2(np.sqrt(a), np.sqrt(1 - a))
    mat = (6_371_000.0 * c * 1.3).tolist()
    for i in range(n):
        mat[i][i] = 0.0
    return DistanceMatrix(distances_m=mat, source="approximate", approximate=True)


# OSRM عمومی معمولاً بالای ~100 نقطه را برای /table رد می‌کند
OSRM_POINT_LIMIT = 80


async def get_distance_matrix(points: list[LatLng]) -> DistanceMatrix:
    """اول OSRM؛ اگر نشد یا نقطه زیاد بود → تقریب."""
    if len(points) > OSRM_POINT_LIMIT:
        logger.info(
            "Skipping OSRM for %s points (limit %s); using Haversine×1.3",
            len(points),
            OSRM_POINT_LIMIT,
        )
        return build_haversine_matrix(points)
    matrix = await fetch_osrm_table(points)
    if matrix is not None:
        return matrix
    return build_haversine_matrix(points)


async def fetch_osrm_route(
    points: list[LatLng],
    base_url: str | None = None,
    timeout_sec: float = 30.0,
) -> list[LatLng] | None:
    """
    OSRM /route = شکل مسیر روی خیابان بین توقف‌ها.
    فقط برای نمایش نقشه است (نه برای خودِ حل VRP).
    """
    if len(points) < 2:
        return list(points)

    url_base = _resolve_osrm_base(base_url)
    url = f"{url_base}/route/v1/driving/{_coords_param(points)}"
    params = {"overview": "full", "geometries": "geojson"}

    try:
        async with httpx.AsyncClient(timeout=timeout_sec) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:  # noqa: BLE001
        logger.warning("OSRM route failed: %s", exc)
        return None

    if data.get("code") != "Ok" or not data.get("routes"):
        logger.warning("OSRM route unexpected payload: %s", data.get("code"))
        return None

    coords = data["routes"][0].get("geometry", {}).get("coordinates") or []
    if len(coords) < 2:
        return None
    # GeoJSON: [lng, lat] → ما lat/lng برمی‌گردانیم
    return [LatLng(lat=float(c[1]), lng=float(c[0])) for c in coords]


async def fetch_routes_geometries(
    stop_lists: list[list[LatLng]],
    concurrency: int = 6,
) -> list[list[LatLng] | None]:
    """برای چند مسیر هم‌زمان هندسه جاده می‌گیرد (با سقف همزمانی)."""
    import asyncio

    sem = asyncio.Semaphore(concurrency)

    async def one(points: list[LatLng]) -> list[LatLng] | None:
        async with sem:
            return await fetch_osrm_route(points)

    return list(await asyncio.gather(*[one(pts) for pts in stop_lists]))


def _pair_key(a: LatLng, b: LatLng) -> tuple[float, float, float, float]:
    return (round(a.lat, 6), round(a.lng, 6), round(b.lat, 6), round(b.lng, 6))


async def road_distance_m(
    a: LatLng,
    b: LatLng,
    base_url: str | None = None,
    timeout_sec: float = 20.0,
    client: httpx.AsyncClient | None = None,
) -> float | None:
    """فاصله جاده‌ای OSRM /route (متر). None اگر سرویس در دسترس نباشد."""
    if abs(a.lat - b.lat) < 1e-9 and abs(a.lng - b.lng) < 1e-9:
        return 0.0
    url_base = _resolve_osrm_base(base_url)
    url = f"{url_base}/route/v1/driving/{_coords_param([a, b])}"
    params = {"overview": "false"}
    try:
        if client is None:
            async with httpx.AsyncClient(timeout=timeout_sec) as owned:
                resp = await owned.get(url, params=params)
                resp.raise_for_status()
                data = resp.json()
        else:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:  # noqa: BLE001
        logger.warning("OSRM road distance failed: %s", exc)
        return None
    if data.get("code") != "Ok" or not data.get("routes"):
        return None
    dist = data["routes"][0].get("distance")
    if dist is None:
        return None
    return float(dist)


async def prefetch_road_distances(
    pairs: list[tuple[LatLng, LatLng]],
    *,
    concurrency: int = 12,
    base_url: str | None = None,
    timeout_sec: float = 20.0,
) -> dict[tuple[float, float, float, float], float]:
    """
    چند جفت فاصله را موازی می‌گیرد.
    کلید = مختصات گردشده؛ مقدار همیشه متر (OSRM یا Haversine×1.3).
    """
    import asyncio

    unique: dict[tuple[float, float, float, float], tuple[LatLng, LatLng]] = {}
    for a, b in pairs:
        key = _pair_key(a, b)
        rev = _pair_key(b, a)
        if key in unique or rev in unique:
            continue
        unique[key] = (a, b)

    out: dict[tuple[float, float, float, float], float] = {}
    if not unique:
        return out

    sem = asyncio.Semaphore(concurrency)
    items = list(unique.items())

    async with httpx.AsyncClient(timeout=timeout_sec) as client:

        async def one(
            key: tuple[float, float, float, float], a: LatLng, b: LatLng
        ) -> None:
            async with sem:
                road = await road_distance_m(
                    a, b, base_url=base_url, timeout_sec=timeout_sec, client=client
                )
            if road is None:
                road = approximate_road_m(a.lat, a.lng, b.lat, b.lng)
            out[key] = float(road)
            out[_pair_key(b, a)] = float(road)

        await asyncio.gather(*[one(k, a, b) for k, (a, b) in items])

    return out


async def snap_to_road(
    lat: float,
    lng: float,
    base_url: str | None = None,
    timeout_sec: float = 10.0,
) -> LatLng | None:
    """نزدیک‌ترین نقطه روی شبکهٔ driving (OSRM /nearest)."""
    url_base = _resolve_osrm_base(base_url)
    url = f"{url_base}/nearest/v1/driving/{lng},{lat}"
    try:
        async with httpx.AsyncClient(timeout=timeout_sec) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:  # noqa: BLE001 — soft fallback
        logger.warning("OSRM nearest failed: %s", exc)
        return None

    if data.get("code") != "Ok" or not data.get("waypoints"):
        logger.warning("OSRM nearest unexpected payload: %s", data.get("code"))
        return None

    loc = data["waypoints"][0].get("location")
    if not loc or len(loc) < 2:
        return None
    return LatLng(lat=float(loc[1]), lng=float(loc[0]))
