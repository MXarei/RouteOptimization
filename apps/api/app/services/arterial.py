"""
Snap نقطه به خیابان اصلی OSM (مسیرهای زرد نقشه: trunk/primary/secondary/tertiary).

ترتیب:
1) GeoJSON محلی (کش) — بدون VPN
2) Overpass — اختیاری؛ در صورت موفقیت به کش merge می‌شود
3) OSM API /map — بدون VPN؛ راه‌های شریانی اطراف نقطه را می‌گیرد و به کش می‌نویسد

caller اگر None گرفت نباید به کوچهٔ مسکونی (OSRM nearest) برگردد.
"""

from __future__ import annotations

import json
import logging
import math
import os
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import httpx

from app.models import BUS_LANDMARK_NEAR_M, LatLng

logger = logging.getLogger(__name__)

_DEFAULT_MIRRORS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.openstreetmap.ru/cgi/interpreter",
)

SEARCH_RADIUS_M = 1500
ARTERIAL_HIGHWAYS = frozenset({"trunk", "primary", "secondary", "tertiary"})
STATION_HIGHWAYS = frozenset({"primary", "secondary", "tertiary"})
FORBIDDEN_STATION_HIGHWAYS = frozenset(
    {
        "motorway",
        "motorway_link",
        "residential",
        "living_street",
        "service",
        "footway",
        "path",
        "unclassified",
    }
)
LANDMARK_RANK = {
    "roundabout": 0,
    "four_way": 1,
    "traffic_signal": 2,
    "named_place": 3,
    "arterial": 4,
}
OSM_MAP_URL = "https://api.openstreetmap.org/api/0.6/map"
_warned_all_down = False

_segments_cache: list[list[tuple[float, float]]] | None = None
_segments_path_used: str | None = None


def _default_arterial_path() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "arterials" / "isfahan.geojson"


def clear_arterial_cache() -> None:
    global _segments_cache, _segments_path_used
    _segments_cache = None
    _segments_path_used = None


def _resolve_arterial_path(path: str | None = None) -> Path:
    raw = (path or os.getenv("ARTERIAL_GEOJSON") or "").strip()
    if raw:
        return Path(raw)
    return _default_arterial_path()


def _append_features_to_segments(
    segs: list[list[tuple[float, float]]], features: list[Any]
) -> None:
    for feat in features:
        geom = (feat or {}).get("geometry") or {}
        gtype = geom.get("type")
        coords = geom.get("coordinates") or []
        if gtype == "LineString":
            segs.append([(float(c[1]), float(c[0])) for c in coords])
        elif gtype == "MultiLineString":
            for line in coords:
                segs.append([(float(c[1]), float(c[0])) for c in line])


def _sibling_arterial_files(main: Path) -> list[Path]:
    """Extra GeoJSON patches next to the main Isfahan cache (same folder only)."""
    parent = main.parent
    if parent.name != "arterials" or not parent.is_dir():
        return []
    return sorted(
        p for p in parent.glob("*.geojson") if p.resolve() != main.resolve()
    )


def load_arterial_segments(path: str | None = None) -> list[list[tuple[float, float]]]:
    """Load LineString/MultiLineString coords as list of (lat,lng) polylines. Cached per path."""
    global _segments_cache, _segments_path_used
    p = _resolve_arterial_path(path)
    key = str(p.resolve()) if p.exists() else str(p)
    if _segments_cache is not None and _segments_path_used == key:
        return _segments_cache
    segs: list[list[tuple[float, float]]] = []
    files: list[Path] = []
    if p.is_file():
        files.append(p)
    files.extend(_sibling_arterial_files(p))
    for fp in files:
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not read arterial file %s: %s", fp, exc)
            continue
        _append_features_to_segments(segs, data.get("features") or [])
    _segments_cache = segs
    _segments_path_used = key
    return segs


def snap_to_local_arterial(
    lat: float,
    lng: float,
    *,
    radius_m: float = SEARCH_RADIUS_M,
    path: str | None = None,
) -> LatLng | None:
    """نزدیک‌ترین نقطه روی خیابان شریانی محلی، اگر داخل شعاع باشد."""
    best: LatLng | None = None
    best_d = float("inf")
    pad_lat = radius_m / 111_320.0
    pad_lng = radius_m / (111_320.0 * max(0.2, math.cos(math.radians(lat))))
    for coords in load_arterial_segments(path):
        if len(coords) < 2:
            continue
        min_lat = max_lat = coords[0][0]
        min_lng = max_lng = coords[0][1]
        for a_lat, a_lng in coords:
            if a_lat < min_lat:
                min_lat = a_lat
            elif a_lat > max_lat:
                max_lat = a_lat
            if a_lng < min_lng:
                min_lng = a_lng
            elif a_lng > max_lng:
                max_lng = a_lng
        if (
            lat < min_lat - pad_lat
            or lat > max_lat + pad_lat
            or lng < min_lng - pad_lng
            or lng > max_lng + pad_lng
        ):
            continue
        for i in range(len(coords) - 1):
            a_lat, a_lng = coords[i]
            b_lat, b_lng = coords[i + 1]
            proj = _project_point_to_segment(lat, lng, a_lat, a_lng, b_lat, b_lng)
            d = _hav_m(lat, lng, proj.lat, proj.lng)
            if d < best_d:
                best_d = d
                best = proj
    if best is None or best_d > radius_m:
        return None
    return best


def _mirrors() -> list[str]:
    custom = (os.getenv("OVERPASS_URL") or "").strip()
    out: list[str] = []
    if custom:
        out.append(custom.rstrip("/"))
    for m in _DEFAULT_MIRRORS:
        if m not in out:
            out.append(m)
    return out


def _hav_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _project_point_to_segment(
    lat: float,
    lng: float,
    a_lat: float,
    a_lng: float,
    b_lat: float,
    b_lng: float,
) -> LatLng:
    cos_lat = max(0.2, math.cos(math.radians(lat)))
    ax, ay = a_lng * cos_lat, a_lat
    bx, by = b_lng * cos_lat, b_lat
    px, py = lng * cos_lat, lat
    dx, dy = bx - ax, by - ay
    len2 = dx * dx + dy * dy
    if len2 <= 1e-18:
        return LatLng(lat=a_lat, lng=a_lng)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / len2))
    qx, qy = ax + t * dx, ay + t * dy
    return LatLng(lat=qy, lng=qx / cos_lat)


def _nearest_on_ways(lat: float, lng: float, elements: list[dict[str, Any]]) -> LatLng | None:
    nodes: dict[int, tuple[float, float]] = {}
    for el in elements:
        if el.get("type") == "node":
            nodes[int(el["id"])] = (float(el["lat"]), float(el["lon"]))

    best: LatLng | None = None
    best_d = float("inf")
    for el in elements:
        if el.get("type") != "way":
            continue
        refs = el.get("nodes") or []
        coords: list[tuple[float, float]] = []
        for nid in refs:
            if nid in nodes:
                coords.append(nodes[nid])
        for i in range(len(coords) - 1):
            a_lat, a_lng = coords[i]
            b_lat, b_lng = coords[i + 1]
            proj = _project_point_to_segment(lat, lng, a_lat, a_lng, b_lat, b_lng)
            d = _hav_m(lat, lng, proj.lat, proj.lng)
            if d < best_d:
                best_d = d
                best = proj
    return best


def _features_from_overpass_elements(elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert Overpass `out body` / `out geom` elements to GeoJSON LineString features."""
    nodes: dict[int, tuple[float, float]] = {}
    for el in elements:
        if el.get("type") == "node":
            nodes[int(el["id"])] = (float(el["lat"]), float(el["lon"]))

    features: list[dict[str, Any]] = []
    for el in elements:
        if el.get("type") != "way":
            continue
        tags = el.get("tags") or {}
        hw = tags.get("highway", "")
        if hw not in ARTERIAL_HIGHWAYS:
            continue
        coords_lnglat: list[list[float]] = []
        geom = el.get("geometry")
        if geom:
            coords_lnglat = [[float(p["lon"]), float(p["lat"])] for p in geom]
        else:
            for nid in el.get("nodes") or []:
                if nid not in nodes:
                    coords_lnglat = []
                    break
                lat, lon = nodes[nid]
                coords_lnglat.append([lon, lat])
        if len(coords_lnglat) < 2:
            continue
        features.append(
            {
                "type": "Feature",
                "properties": {"highway": hw, "osm_id": el.get("id")},
                "geometry": {"type": "LineString", "coordinates": coords_lnglat},
            }
        )
    return features


def merge_features_into_local_cache(
    new_features: list[dict[str, Any]],
    *,
    path: str | None = None,
) -> int:
    """
    Merge LineString features into local GeoJSON by osm_id (keep longer geometry).
    Returns number of features after merge. No-op if new_features empty.
    """
    if not new_features:
        return 0
    out_path = _resolve_arterial_path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    by_id: dict[Any, dict[str, Any]] = {}
    if out_path.is_file():
        try:
            existing = json.loads(out_path.read_text(encoding="utf-8"))
            for feat in existing.get("features") or []:
                oid = (feat.get("properties") or {}).get("osm_id")
                if oid is not None:
                    by_id[oid] = feat
                else:
                    by_id[id(feat)] = feat
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not read arterial cache %s: %s", out_path, exc)

    added = 0
    for feat in new_features:
        oid = (feat.get("properties") or {}).get("osm_id")
        coords = (feat.get("geometry") or {}).get("coordinates") or []
        n = len(coords)
        if oid is None:
            by_id[id(feat)] = feat
            added += 1
            continue
        prev = by_id.get(oid)
        if prev is None:
            by_id[oid] = feat
            added += 1
            continue
        prev_n = len((prev.get("geometry") or {}).get("coordinates") or [])
        if n > prev_n:
            by_id[oid] = feat

    fc = {
        "type": "FeatureCollection",
        "properties": {
            "highways": sorted(ARTERIAL_HIGHWAYS),
            "source": "overpass_cache",
        },
        "features": list(by_id.values()),
    }
    out_path.write_text(json.dumps(fc, ensure_ascii=False), encoding="utf-8")
    clear_arterial_cache()
    logger.info(
        "Arterial cache updated %s (%s features, +%s new ids)",
        out_path,
        len(fc["features"]),
        added,
    )
    return len(fc["features"])


def merge_overpass_elements_into_cache(elements: list[dict[str, Any]]) -> int:
    return merge_features_into_local_cache(_features_from_overpass_elements(elements))


def _bbox_around(
    lat: float, lng: float, radius_m: float
) -> tuple[float, float, float, float]:
    """west, south, east, north."""
    dlat = radius_m / 111_320.0
    dlng = radius_m / (111_320.0 * max(0.2, math.cos(math.radians(lat))))
    return (lng - dlng, lat - dlat, lng + dlng, lat + dlat)


def _overpass_highway_union(radius_m: float, lat: float, lng: float) -> str:
    parts = [
        f'way["highway"="{hw}"](around:{int(radius_m)},{lat},{lng});'
        for hw in sorted(ARTERIAL_HIGHWAYS)
    ]
    return "\n      ".join(parts)


def _features_from_osm_xml(xml_text: str) -> list[dict[str, Any]]:
    """Parse OSM API 0.6 map XML → arterial LineString features."""
    root = ET.fromstring(xml_text)
    nodes: dict[str, tuple[float, float]] = {}
    for node in root.findall("node"):
        nid = node.get("id")
        if nid is None:
            continue
        nodes[nid] = (float(node.get("lat", "0")), float(node.get("lon", "0")))

    features: list[dict[str, Any]] = []
    for way in root.findall("way"):
        tags = {t.get("k"): t.get("v") for t in way.findall("tag")}
        hw = tags.get("highway", "")
        if hw not in ARTERIAL_HIGHWAYS:
            continue
        coords_lnglat: list[list[float]] = []
        for nd in way.findall("nd"):
            ref = nd.get("ref")
            if ref not in nodes:
                coords_lnglat = []
                break
            nlat, nlon = nodes[ref]
            coords_lnglat.append([nlon, nlat])
        if len(coords_lnglat) < 2:
            continue
        wid = way.get("id")
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "highway": hw,
                    "osm_id": int(wid) if wid and wid.isdigit() else wid,
                    "name": tags.get("name") or tags.get("name:en"),
                },
                "geometry": {"type": "LineString", "coordinates": coords_lnglat},
            }
        )
    return features


def _elements_from_arterial_features(
    features: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Synthetic Overpass-like elements for _nearest_on_ways."""
    elements: list[dict[str, Any]] = []
    next_nid = -1
    for feat in features:
        coords = (feat.get("geometry") or {}).get("coordinates") or []
        if len(coords) < 2:
            continue
        node_ids: list[int] = []
        for lng, lat in coords:
            nid = next_nid
            next_nid -= 1
            node_ids.append(nid)
            elements.append(
                {"type": "node", "id": nid, "lat": float(lat), "lon": float(lng)}
            )
        props = feat.get("properties") or {}
        elements.append(
            {
                "type": "way",
                "id": props.get("osm_id"),
                "nodes": node_ids,
                "tags": {"highway": props.get("highway", "")},
            }
        )
    return elements


async def _snap_overpass(
    lat: float,
    lng: float,
    *,
    radius_m: float = SEARCH_RADIUS_M,
    timeout_sec: float = 20.0,
    persist: bool = True,
) -> LatLng | None:
    """نزدیک‌ترین نقطه روی راه شریانی از Overpass؛ در صورت موفقیت به کش محلی می‌نویسد."""
    global _warned_all_down

    query = f"""
    [out:json][timeout:25];
    (
      {_overpass_highway_union(radius_m, lat, lng)}
    );
    (._;>;);
    out body;
    """

    errors: list[str] = []
    headers = {
        "User-Agent": "DriverRouteOptimization/1.0 (arterial-snap)",
        "Accept": "application/json",
    }
    async with httpx.AsyncClient(timeout=timeout_sec, headers=headers) as client:
        for url in _mirrors():
            try:
                resp = await client.post(url, data={"data": query})
                resp.raise_for_status()
                data = resp.json()
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{url}: {exc}")
                continue

            elements = data.get("elements") or []
            if not elements:
                errors.append(f"{url}: empty elements")
                continue
            pt = _nearest_on_ways(lat, lng, elements)
            if pt is not None:
                _warned_all_down = False
                if persist:
                    try:
                        merge_overpass_elements_into_cache(elements)
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("Arterial cache merge failed: %s", exc)
                return pt
            errors.append(f"{url}: no geometry match")

    if not _warned_all_down:
        _warned_all_down = True
        logger.warning(
            "Overpass arterial unreachable (%s). Falling back to OSM API /map.",
            "; ".join(errors[:3]),
        )
    return None


async def _snap_osm_api(
    lat: float,
    lng: float,
    *,
    radius_m: float = SEARCH_RADIUS_M,
    timeout_sec: float = 30.0,
    persist: bool = True,
) -> LatLng | None:
    """OSM public map API — بدون VPN؛ خیابان‌های زرد اطراف نقطه."""
    west, south, east, north = _bbox_around(lat, lng, radius_m)
    # OSM /map rejects huge bboxes; keep radius sane.
    url = f"{OSM_MAP_URL}?bbox={west:.6f},{south:.6f},{east:.6f},{north:.6f}"
    headers = {
        "User-Agent": "DriverRouteOptimization/1.0 (arterial-snap-osm-api)",
        "Accept": "application/xml",
    }
    try:
        async with httpx.AsyncClient(timeout=timeout_sec, headers=headers) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            xml_text = resp.text
    except Exception as exc:  # noqa: BLE001
        logger.warning("OSM API arterial fetch failed: %s", exc)
        return None

    features = _features_from_osm_xml(xml_text)
    if not features:
        logger.warning(
            "OSM API map returned no arterial ways near %.5f,%.5f", lat, lng
        )
        return None

    if persist:
        try:
            merge_features_into_local_cache(features)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Arterial OSM-API cache merge failed: %s", exc)

    elements = _elements_from_arterial_features(features)
    return _nearest_on_ways(lat, lng, elements)


async def snap_to_arterial(
    lat: float,
    lng: float,
    *,
    radius_m: float = SEARCH_RADIUS_M,
    timeout_sec: float = 25.0,
) -> LatLng | None:
    """کش محلی → Overpass → OSM API. فقط خیابان اصلی (نه کوچه)."""
    local = snap_to_local_arterial(lat, lng, radius_m=radius_m)
    if local is not None:
        return local
    remote = await _snap_overpass(
        lat, lng, radius_m=radius_m, timeout_sec=timeout_sec, persist=True
    )
    if remote is not None:
        return remote
    return await _snap_osm_api(
        lat, lng, radius_m=radius_m, timeout_sec=max(timeout_sec, 30.0), persist=True
    )


def _way_allowed(highway: str, has_landmark: bool) -> bool:
    if highway in FORBIDDEN_STATION_HIGHWAYS:
        return False
    if highway in STATION_HIGHWAYS:
        return True
    return highway == "trunk" and has_landmark


def snap_to_landmark_geometry(
    lat: float,
    lng: float,
    *,
    ways: list[dict[str, Any]],
    landmarks: list[dict[str, Any]],
    radius_m: float = SEARCH_RADIUS_M,
    landmark_near_m: float = BUS_LANDMARK_NEAR_M,
) -> tuple[LatLng, str, str] | None:
    """Pick best (point, kind, highway) on an allowed urban main street."""
    best: tuple[int, float, LatLng, str, str] | None = None

    nearby_lm = [
        lm
        for lm in landmarks
        if _hav_m(lat, lng, float(lm["lat"]), float(lm["lng"])) <= landmark_near_m
    ]

    for way in ways:
        hw = str(way.get("highway") or "")
        coords: list[tuple[float, float]] = list(way.get("coords") or [])
        if len(coords) < 2:
            continue
        best_proj: LatLng | None = None
        best_pd = float("inf")
        for i in range(len(coords) - 1):
            proj = _project_point_to_segment(
                lat, lng, coords[i][0], coords[i][1], coords[i + 1][0], coords[i + 1][1]
            )
            d = _hav_m(lat, lng, proj.lat, proj.lng)
            if d < best_pd:
                best_pd = d
                best_proj = proj
        if best_proj is None or best_pd > radius_m:
            continue

        hit_lm: tuple[str, LatLng] | None = None
        hit_d = float("inf")
        for lm in nearby_lm:
            lm_lat, lm_lng = float(lm["lat"]), float(lm["lng"])
            lm_best: LatLng | None = None
            lm_pd = float("inf")
            for i in range(len(coords) - 1):
                proj = _project_point_to_segment(
                    lm_lat,
                    lm_lng,
                    coords[i][0],
                    coords[i][1],
                    coords[i + 1][0],
                    coords[i + 1][1],
                )
                d = _hav_m(lm_lat, lm_lng, proj.lat, proj.lng)
                if d < lm_pd:
                    lm_pd = d
                    lm_best = proj
            if lm_best is None or lm_pd > 80.0:
                continue
            if lm_pd < hit_d:
                hit_d = lm_pd
                hit_lm = (str(lm["kind"]), lm_best)

        has_lm = hit_lm is not None
        if not _way_allowed(hw, has_lm):
            continue
        if has_lm:
            kind, pt = hit_lm
            seed_d = _hav_m(lat, lng, pt.lat, pt.lng)
        else:
            kind, pt, seed_d = "arterial", best_proj, best_pd
        rank = LANDMARK_RANK.get(kind, 9)
        cand = (rank, seed_d, pt, kind, hw)
        if best is None or cand[:2] < best[:2]:
            best = cand

    if best is None:
        return None
    return best[2], best[3], best[4]


def _landmarks_and_ways_from_osm_xml(
    xml_text: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    root = ET.fromstring(xml_text)
    nodes: dict[str, tuple[float, float, dict[str, str]]] = {}
    for node in root.findall("node"):
        nid = node.get("id")
        if nid is None:
            continue
        tags = {t.get("k") or "": t.get("v") or "" for t in node.findall("tag")}
        nodes[nid] = (
            float(node.get("lat", "0")),
            float(node.get("lon", "0")),
            tags,
        )

    landmarks: list[dict[str, Any]] = []
    for nlat, nlon, tags in nodes.values():
        hw = tags.get("highway", "")
        if hw in {"traffic_signals", "mini_roundabout"} or tags.get("crossing") == "traffic_signals":
            kind = "roundabout" if hw == "mini_roundabout" else "traffic_signal"
            landmarks.append({"kind": kind, "lat": nlat, "lng": nlon})
        elif tags.get("junction") == "roundabout":
            landmarks.append({"kind": "roundabout", "lat": nlat, "lng": nlon})
        elif tags.get("public_transport") == "station" or tags.get("amenity") == "bus_station":
            landmarks.append({"kind": "named_place", "lat": nlat, "lng": nlon})

    ways: list[dict[str, Any]] = []
    node_way_count: dict[str, int] = {}
    for way in root.findall("way"):
        tags = {t.get("k") or "": t.get("v") or "" for t in way.findall("tag")}
        hw = tags.get("highway", "")
        refs = [nd.get("ref") or "" for nd in way.findall("nd")]
        coords: list[tuple[float, float]] = []
        ok = True
        for ref in refs:
            if ref not in nodes:
                ok = False
                break
            coords.append((nodes[ref][0], nodes[ref][1]))
        if not ok or len(coords) < 2:
            continue
        if tags.get("junction") == "roundabout" or hw == "mini_roundabout":
            mid = coords[len(coords) // 2]
            landmarks.append({"kind": "roundabout", "lat": mid[0], "lng": mid[1]})
        if hw not in STATION_HIGHWAYS and hw != "trunk":
            continue
        ways.append({"highway": hw, "coords": coords})
        for ref in refs:
            node_way_count[ref] = node_way_count.get(ref, 0) + 1
    for ref, cnt in node_way_count.items():
        if cnt >= 2 and ref in nodes:
            nlat, nlon, _ = nodes[ref]
            landmarks.append({"kind": "four_way", "lat": nlat, "lng": nlon})
    return ways, landmarks


async def _landmark_ways_from_osm_api(
    lat: float,
    lng: float,
    *,
    radius_m: float = SEARCH_RADIUS_M,
    timeout_sec: float = 30.0,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]] | None:
    west, south, east, north = _bbox_around(lat, lng, min(radius_m, 400.0))
    url = f"{OSM_MAP_URL}?bbox={west:.6f},{south:.6f},{east:.6f},{north:.6f}"
    headers = {
        "User-Agent": "DriverRouteOptimization/1.0 (landmark-snap-osm-api)",
        "Accept": "application/xml",
    }
    try:
        async with httpx.AsyncClient(timeout=timeout_sec, headers=headers) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            xml_text = resp.text
    except Exception as exc:  # noqa: BLE001
        logger.warning("OSM API landmark fetch failed: %s", exc)
        return None
    ways, lms = _landmarks_and_ways_from_osm_xml(xml_text)
    if not ways:
        return None
    return ways, lms


async def snap_to_landmark(
    lat: float,
    lng: float,
    *,
    radius_m: float = SEARCH_RADIUS_M,
) -> tuple[LatLng, str] | None:
    """Local arterial ways first; OSM API to enrich landmarks. No OSRM nearest."""
    segs = load_arterial_segments()
    local_ways = [
        {"highway": "secondary", "coords": coords}
        for coords in segs
        if len(coords) >= 2
    ]
    local = snap_to_landmark_geometry(
        lat, lng, ways=local_ways, landmarks=[], radius_m=radius_m
    )
    osm = await _landmark_ways_from_osm_api(lat, lng, radius_m=radius_m)
    if osm is not None:
        mixed_ways, lms = osm
        hit = snap_to_landmark_geometry(
            lat, lng, ways=mixed_ways + local_ways, landmarks=lms, radius_m=radius_m
        )
        if hit is not None:
            pt, kind, _hw = hit
            return pt, kind
    if local is None:
        return None
    return local[0], local[1]
