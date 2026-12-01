"""OSRM /table client with Haversine×1.3 fallback."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

import httpx

from app.domain.geometry import approximate_road_m
from app.models import LatLng

logger = logging.getLogger(__name__)

DEFAULT_OSRM_URL = "http://router.project-osrm.org"


@dataclass
class DistanceMatrix:
    """Square distance matrix in meters (float)."""

    distances_m: list[list[float]]
    source: str  # "osrm" | "approximate"
    approximate: bool


def _coords_param(points: list[LatLng]) -> str:
    # OSRM expects lng,lat
    return ";".join(f"{p.lng},{p.lat}" for p in points)


async def fetch_osrm_table(
    points: list[LatLng],
    base_url: str | None = None,
    timeout_sec: float = 20.0,
) -> DistanceMatrix | None:
    """Call OSRM /table with annotations=distance. Returns None on failure."""
    if len(points) < 2:
        return DistanceMatrix(
            distances_m=[[0.0]],
            source="osrm",
            approximate=False,
        )

    url_base = (base_url or os.getenv("OSRM_URL") or DEFAULT_OSRM_URL).rstrip("/")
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

    # Replace nulls with large penalty / approximate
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
    """Fallback matrix: Haversine × 1.3."""
    n = len(points)
    mat: list[list[float]] = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            mat[i][j] = approximate_road_m(
                points[i].lat, points[i].lng, points[j].lat, points[j].lng
            )
    return DistanceMatrix(distances_m=mat, source="approximate", approximate=True)


# Public OSRM usually rejects /table above ~100 coordinates.
OSRM_POINT_LIMIT = 80


async def get_distance_matrix(points: list[LatLng]) -> DistanceMatrix:
    """Prefer OSRM; fall back to approximate road distance."""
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
    OSRM /route geometry along roads.
    Returns ordered lat/lng points, or None on failure.
    """
    if len(points) < 2:
        return list(points)

    url_base = (base_url or os.getenv("OSRM_URL") or DEFAULT_OSRM_URL).rstrip("/")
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
    # GeoJSON is [lng, lat]
    return [LatLng(lat=float(c[1]), lng=float(c[0])) for c in coords]


async def fetch_routes_geometries(
    stop_lists: list[list[LatLng]],
    concurrency: int = 6,
) -> list[list[LatLng] | None]:
    """Fetch road geometries for many routes with bounded concurrency."""
    import asyncio

    sem = asyncio.Semaphore(concurrency)

    async def one(points: list[LatLng]) -> list[LatLng] | None:
        async with sem:
            return await fetch_osrm_route(points)

    return list(await asyncio.gather(*[one(pts) for pts in stop_lists]))
