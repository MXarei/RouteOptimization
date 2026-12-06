"""One-shot: read browser CDP Runtime.evaluate dump → b64 parts → isfahan.geojson.

Use when a CDP log already contains the full triple-split payload, e.g. after:
  window.__gjGzB64 split into p0,p1,p2 in the browser session.

Default log path is overridden with --log PATH.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LOG = Path(
    r"C:\Users\14023765\.cursor\browser-logs"
    r"\cdp-response-Runtime.evaluate-2026-12-06T08-04-25-123Z.json"
)
ART = ROOT / "apps" / "api" / "data" / "arterials"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", type=Path, default=DEFAULT_LOG)
    args = ap.parse_args()
    if not args.log.is_file():
        sys.exit(f"CDP log not found: {args.log}")
    outer = json.loads(args.log.read_text(encoding="utf-8"))
    payload = json.loads(outer["result"]["value"])
    for key, name in (("p0", "part01"), ("p1", "part02"), ("p2", "part03")):
        (ART / f"isfahan.geojson.gz.b64.{name}").write_text(
            payload[key], encoding="ascii"
        )
    total = sum(len(payload[k]) for k in ("p0", "p1", "p2"))
    print(f"wrote parts, b64_len={total} expected={payload.get('total')}")
    subprocess.check_call([sys.executable, str(ROOT / "scripts" / "decode_isfahan_gz_b64.py")])


if __name__ == "__main__":
    main()