"""Print coverage stats for isfahan.geojson (no network)."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "apps" / "api" / "data" / "arterials" / "isfahan.geojson"


def main() -> None:
    data = json.loads(PATH.read_text(encoding="utf-8"))
    feats = data.get("features") or []
    lats: list[float] = []
    lngs: list[float] = []
    for f in feats:
        coords = ((f.get("geometry") or {}).get("coordinates")) or []
        for c in coords:
            if len(c) >= 2:
                lngs.append(float(c[0]))
                lats.append(float(c[1]))
    print("features", len(feats), "vertices", len(lats))
    if not lats:
        return
    print("lat", min(lats), max(lats))
    print("lng", min(lngs), max(lngs))
    # bins near demo center
    cy, cx = 32.6546, 51.6680
    near = 0
    for la, lo in zip(lats, lngs):
        if abs(la - cy) < 0.02 and abs(lo - cx) < 0.02:
            near += 1
    print("verts_within_~2km_of_center", near)
    # sample hubs from demo
    hubs = [
        ("center", 32.6546, 51.6680),
        ("north", 32.72, 51.67),
        ("najafabad", 32.634, 51.367),
        ("shahinshahr", 32.863, 51.553),
    ]
    for name, la0, lo0 in hubs:
        best = 1e18
        for la, lo in zip(lats, lngs):
            # rough meters
            d = ((la - la0) * 111_000) ** 2 + ((lo - lo0) * 95_000) ** 2
            if d < best:
                best = d
        print(f"nearest_vertex_m[{name}]", round(best**0.5))


if __name__ == "__main__":
    main()
