"""Hard Near Assignment: each passenger may only be assigned to m nearest drivers."""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.geometry import haversine_m
from app.models import NamedPoint

NEAR_K_LADDER: tuple[int, ...] = (6, 10, 15, 25)


@dataclass(frozen=True)
class NearConstraints:
    """passenger_id -> frozenset of allowed driver ids."""

    allowed: dict[str, frozenset[str]]
    k_used: int


def nearest_driver_ids(
    passenger: NamedPoint,
    drivers: list[NamedPoint],
    k: int,
) -> list[str]:
    """Return up to k nearest driver ids by Haversine distance."""
    ranked = sorted(
        drivers,
        key=lambda d: haversine_m(passenger.lat, passenger.lng, d.lat, d.lng),
    )
    return [d.id for d in ranked[:k]]


def build_near_constraints(
    drivers: list[NamedPoint],
    passengers: list[NamedPoint],
    k: int,
) -> NearConstraints:
    """Build hard near-assignment sets for a given k."""
    n_drivers = len(drivers)
    effective_k = min(k, n_drivers)
    allowed: dict[str, frozenset[str]] = {}
    for p in passengers:
        ids = nearest_driver_ids(p, drivers, effective_k)
        allowed[p.id] = frozenset(ids)
    return NearConstraints(allowed=allowed, k_used=effective_k)


def near_k_candidates(n_drivers: int) -> list[int]:
    """Ladder of k values ending with all drivers if needed."""
    seen: set[int] = set()
    out: list[int] = []
    for k in NEAR_K_LADDER:
        kk = min(k, n_drivers)
        if kk not in seen:
            seen.add(kk)
            out.append(kk)
        if kk >= n_drivers:
            return out
    if n_drivers not in seen:
        out.append(n_drivers)
    return out
