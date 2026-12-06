"""Wait until http://127.0.0.1:8000/health responds (exit 0) or timeout (exit 1)."""

from __future__ import annotations

import sys
import time
import urllib.error
import urllib.request

URL = "http://127.0.0.1:8000/health"
ATTEMPTS = 30
DELAY_SEC = 1.0


def main() -> int:
    for i in range(1, ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(URL, timeout=1.5) as resp:
                if 200 <= getattr(resp, "status", 200) < 300:
                    print(f"API is UP (attempt {i}): {URL}")
                    return 0
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        time.sleep(DELAY_SEC)
    print(f"WARNING: API health not ready after {ATTEMPTS}s: {URL}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
