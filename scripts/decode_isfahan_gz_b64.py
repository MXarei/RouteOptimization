"""Decode local gzip-base64 arterials payload → isfahan.geojson (offline, no network)."""
from __future__ import annotations

import base64
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "apps" / "api" / "data" / "arterials"
OUT = ART / "isfahan.geojson"
MONO = ART / "isfahan.geojson.gz.b64"


def _read_b64() -> str:
    if MONO.is_file():
        return MONO.read_text(encoding="ascii").strip()
    parts = sorted(ART.glob("isfahan.geojson.gz.b64.part0*"))
    if parts:
        return "".join(p.read_text(encoding="ascii") for p in parts).replace(
            "__APPEND__", ""
        )
    chunks = sorted(ART.glob("isfahan.geojson.gz.b64.ch*"))
    if chunks:
        return "".join(p.read_text(encoding="ascii") for p in chunks)
    raise FileNotFoundError(
        "No b64 input under apps/api/data/arterials/ "
        "(isfahan.geojson.gz.b64, .part01-.part03, or .ch* chunks)"
    )


def main() -> None:
    raw = gzip.decompress(base64.b64decode(_read_b64()))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(raw)
    gj = json.loads(raw)
    print(len(gj["features"]), OUT.stat().st_size, OUT)


if __name__ == "__main__":
    main()