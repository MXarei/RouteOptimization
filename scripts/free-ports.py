"""Kill processes listening on given TCP ports (Windows)."""

from __future__ import annotations

import subprocess
import sys


def pids_on_port(port: int) -> set[int]:
    out = subprocess.check_output(["netstat", "-ano"], text=True, errors="ignore")
    found: set[int] = set()
    needle = f":{port}"
    for line in out.splitlines():
        if "LISTENING" not in line.upper():
            continue
        if needle not in line:
            continue
        parts = line.split()
        if not parts:
            continue
        try:
            pid = int(parts[-1])
        except ValueError:
            continue
        if pid > 0:
            found.add(pid)
    return found


def main(argv: list[str]) -> int:
    ports = [int(x) for x in argv] or [5173, 8000]
    for port in ports:
        for pid in sorted(pids_on_port(port)):
            print(f"Killing PID {pid} on port {port}")
            subprocess.run(
                ["taskkill", "/F", "/PID", str(pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
