"""Fetch Isfahan arterial ways → apps/api/data/arterials/isfahan.geojson.

Primary: Overpass (VPN ON for this one-time download).
Fetches 4 bbox tiles independently — keeps successful tiles, retries failed ones
on other mirrors (does not throw away partial progress).

Run via: scripts\\cache-arterials-with-vpn.cmd
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "apps" / "api" / "data" / "arterials" / "isfahan.geojson"
ENV_PATH = ROOT / "apps" / "api" / ".env"

DEFAULT_MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.osm.ch/api/interpreter",
    "https://overpass.openstreetmap.ru/cgi/interpreter",
]

SOUTH, WEST, NORTH, EAST = 32.30, 51.30, 32.90, 51.85
ARTERIAL = frozenset({"trunk", "primary", "secondary", "tertiary"})
UA = "DriverRouteOptimization/1.0 (arterial-cache; local-dev)"


def _load_env_overpass() -> str | None:
    if not ENV_PATH.is_file():
        return None
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, _, v = s.partition("=")
        if k.strip() == "OVERPASS_URL":
            val = v.strip().strip('"').strip("'")
            return val or None
    return os.getenv("OVERPASS_URL")


def _mirrors() -> list[str]:
    out: list[str] = []
    custom = (_load_env_overpass() or "").strip().rstrip("/")
    if custom:
        out.append(custom)
    for m in DEFAULT_MIRRORS:
        if m not in out:
            out.append(m)
    return out


def _bboxes() -> list[tuple[float, float, float, float]]:
    """3×3 grid — smaller queries survive Overpass 502 better; center is its own cell."""
    n_lat, n_lng = 3, 3
    out: list[tuple[float, float, float, float]] = []
    for i in range(n_lat):
        s = SOUTH + (NORTH - SOUTH) * i / n_lat
        n = SOUTH + (NORTH - SOUTH) * (i + 1) / n_lat
        for j in range(n_lng):
            w = WEST + (EAST - WEST) * j / n_lng
            e = WEST + (EAST - WEST) * (j + 1) / n_lng
            out.append((s, w, n, e))
    return out


def _query_for(s: float, w: float, n: float, e: float) -> str:
    return f"""
[out:json][timeout:120];
(
  way["highway"="trunk"]({s},{w},{n},{e});
  way["highway"="primary"]({s},{w},{n},{e});
  way["highway"="secondary"]({s},{w},{n},{e});
  way["highway"="tertiary"]({s},{w},{n},{e});
);
out geom;
"""


def _post_overpass(url: str, query: str) -> dict:
    data = urllib.parse.urlencode({"data": query}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "User-Agent": UA,
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    with urllib.request.urlopen(req, timeout=150) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    if not raw.strip():
        raise ValueError("empty body")
    if raw.lstrip().startswith("<"):
        raise ValueError(f"HTML/XML error body: {raw[:180]!r}")
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"bad JSON ({exc}): {raw[:180]!r}") from exc


def _fetch_one_tile(
    s: float,
    w: float,
    n: float,
    e: float,
    *,
    tile_i: int,
    tile_n: int,
    mirrors: list[str],
) -> list[dict]:
    """Try mirrors until one returns ways (skip empty mirrors that lack the region)."""
    last_err: Exception | None = None
    query = _query_for(s, w, n, e)
    for attempt, url in enumerate(mirrors, 1):
        try:
            host = url.split("/")[2]
            print(f"  tile {tile_i}/{tile_n} via {host} ...", flush=True)
            payload = _post_overpass(url, query)
            els = [el for el in (payload.get("elements") or []) if el.get("type") == "way"]
            print(f"    +{len(els)} ways", flush=True)
            if len(els) == 0 and attempt < len(mirrors):
                print("    empty — trying next mirror", flush=True)
                continue
            return payload.get("elements") or []
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            print(f"    failed: {exc}", file=sys.stderr, flush=True)
            time.sleep(2.5)
            continue
    raise RuntimeError(f"tile {tile_i} failed on all mirrors: {last_err}")


def fetch_overpass_grid() -> dict:
    mirrors = _mirrors()
    boxes = _bboxes()
    print("Mirrors:", ", ".join(mirrors), flush=True)
    print(f"Tiles: {len(boxes)}", flush=True)
    elements: list[dict] = []
    failed: list[int] = []
    for i, (s, w, n, e) in enumerate(boxes, 1):
        print(f"bbox {i}/{len(boxes)} ({s:.2f},{w:.2f},{n:.2f},{e:.2f})", flush=True)
        try:
            chunk = _fetch_one_tile(
                s, w, n, e, tile_i=i, tile_n=len(boxes), mirrors=mirrors
            )
            elements.extend(chunk)
            time.sleep(1.0)  # be polite — reduces 502
        except Exception as exc:  # noqa: BLE001
            print(f"  GIVING UP tile {i}: {exc}", file=sys.stderr, flush=True)
            failed.append(i)
            mirrors = mirrors[1:] + mirrors[:1]
            time.sleep(4.0)

    if failed:
        print(
            f"Warning: missing tiles {failed}; continuing with partial data "
            f"({len(elements)} raw elements).",
            file=sys.stderr,
            flush=True,
        )
    return {"elements": elements}


def overpass_to_geojson(payload: dict) -> dict:
    by_id: dict[int, dict] = {}
    for el in payload.get("elements") or []:
        if el.get("type") != "way":
            continue
        geom = el.get("geometry") or []
        if len(geom) < 2:
            continue
        hw = (el.get("tags") or {}).get("highway", "")
        if hw not in ARTERIAL:
            continue
        oid = int(el["id"])
        coords = [[float(p["lon"]), float(p["lat"])] for p in geom]
        feat = {
            "type": "Feature",
            "properties": {"highway": hw, "osm_id": oid},
            "geometry": {"type": "LineString", "coordinates": coords},
        }
        prev = by_id.get(oid)
        if prev is None or len(coords) > len(prev["geometry"]["coordinates"]):
            by_id[oid] = feat
    return {
        "type": "FeatureCollection",
        "properties": {
            "bbox": [WEST, SOUTH, EAST, NORTH],
            "highways": sorted(ARTERIAL),
            "source": "overpass",
        },
        "features": list(by_id.values()),
    }


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    payload = fetch_overpass_grid()
    gj = overpass_to_geojson(payload)
    if len(gj["features"]) < 100:
        raise SystemExit(
            f"Too few features ({len(gj['features'])}); "
            "retry with VPN / later when Overpass is less busy."
        )
    OUT.write_text(json.dumps(gj, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {len(gj['features'])} features → {OUT}")

    cy, cx = 32.6546, 51.6680
    near = 0
    for f in gj["features"]:
        for c in f["geometry"]["coordinates"]:
            if abs(c[1] - cy) < 0.03 and abs(c[0] - cx) < 0.03:
                near += 1
                break
    print(f"Features touching ~3km of Isfahan center: {near}")
    if near == 0:
        raise SystemExit(
            "Center Isfahan not covered (needed tiles failed). "
            "Re-run this script with VPN in a few minutes."
        )


if __name__ == "__main__":
    main()
