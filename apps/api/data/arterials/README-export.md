# Isfahan arterials GeoJSON export

**Target:** `isfahan.geojson` — **3795** LineString features (OSM API tiles, bbox 32.30–32.90 N, 51.30–51.85 E).

**Payload:** gzip-base64 string length **528200** (`window.__gjGzB64` in browser build session), split as:

| File | Role |
|------|------|
| `isfahan.geojson.gz.b64.part01`–`part03` | Concatenated in sort order (no `__APPEND__` markers when complete) |
| `isfahan.geojson.gz.b64.ch00`–`ch52` | Optional 10 KB chunks (53 files); decoder prefers these if present |

## Assemble (offline, no network)

From repo root:

```bat
scripts\assemble-isfahan-arterial.cmd
```

Or:

```bat
py -3 scripts\decode_isfahan_gz_b64.py
```

Prints: `feature_count bytes path` → expect `3795` and ~1.6 MB at  
`apps\api\data\arterials\isfahan.geojson`.

## Regenerate from OSM (if parts missing)

```bat
py -3 scripts\build_arterials_isfahan.py
```

Same bbox and highway filter as the browser export.

## Fast path from saved CDP triple-split (528 KB log)

If the browser session already produced a CDP log with `p0`/`p1`/`p2` slices of `window.__gjGzB64`:

```bat
py -3 scripts\materialize_isfahan_from_cdp_log.py
py -3 scripts\materialize_isfahan_from_cdp_log.py --log path\to\your\cdp-response.json
```

Default log:  
`C:\Users\14023765\.cursor\browser-logs\cdp-response-Runtime.evaluate-2026-12-06T08-04-25-123Z.json`

## Export progress (disk)

| Asset | Status |
|-------|--------|
| `isfahan.geojson` | **not written yet** (decode pending full b64) |
| `isfahan.geojson.gz.b64.part01` | **~10 000 / 528 200** chars (chunk 0) |
| `part02`, `part03` | placeholders |
| Browser (`window.__gjGzB64`) | **complete** — 53 × 10 KB chunks available |