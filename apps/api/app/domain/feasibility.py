"""Capacity-aware matching pre-check before invoking OR-Tools."""

from __future__ import annotations

from collections import defaultdict

from app.domain.near import NearConstraints

CAPACITY = 3


def matching_feasible(near: NearConstraints, capacity: int = CAPACITY) -> bool:
    """
    Check whether passengers can be assigned to drivers under near constraints
    with each driver capacity at most `capacity` (fewer passengers OK).

    Uses iterative Hall-style greedy: repeatedly assign passengers with the
    fewest remaining options to a least-loaded feasible driver.
    Falls back to DFS backtracking for small residual sets.
    """
    allowed = {pid: set(dids) for pid, dids in near.allowed.items()}
    if not allowed:
        return True

    drivers = sorted({d for s in allowed.values() for d in s})
    if not drivers:
        return False

    load: dict[str, int] = {d: 0 for d in drivers}
    assignment: dict[str, str] = {}

    # Fast path: greedy by scarcest options
    pending = set(allowed.keys())
    while pending:
        # Passengers whose remaining options are empty → infeasible
        options = {
            pid: {d for d in allowed[pid] if load[d] < capacity}
            for pid in pending
        }
        if any(len(opts) == 0 for opts in options.values()):
            # Try backtracking from current partial
            return _backtrack(list(pending), allowed, load, capacity)

        # Pick scarcest passenger
        pid = min(pending, key=lambda p: (len(options[p]), p))
        # Prefer least-loaded driver among options
        did = min(options[pid], key=lambda d: (load[d], d))
        assignment[pid] = did
        load[did] += 1
        pending.remove(pid)

    return all(load[d] <= capacity for d in drivers)


def _backtrack(
    passengers: list[str],
    allowed: dict[str, set[str]],
    load: dict[str, int],
    capacity: int,
) -> bool:
    """DFS residual matching; passengers must all be assigned."""
    if not passengers:
        return True

    # Order by fewest current options
    def opts(pid: str) -> list[str]:
        return sorted(
            (d for d in allowed[pid] if load[d] < capacity),
            key=lambda d: (load[d], d),
        )

    passengers = sorted(passengers, key=lambda p: (len(opts(p)), p))
    pid = passengers[0]
    choices = opts(pid)
    if not choices:
        return False

    rest = passengers[1:]
    for did in choices:
        load[did] += 1
        if _backtrack(rest, allowed, load, capacity):
            return True
        load[did] -= 1
    return False


def driver_loads_upper_bound(near: NearConstraints) -> dict[str, int]:
    """How many passengers list each driver in their near set."""
    counts: dict[str, int] = defaultdict(int)
    for dids in near.allowed.values():
        for d in dids:
            counts[d] += 1
    return dict(counts)
