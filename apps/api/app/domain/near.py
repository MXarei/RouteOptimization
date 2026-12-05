"""
Near Assignment = قانون همسایگی

هر مسافر فقط مجاز است به k نزدیک‌ترین راننده وصل شود (نه به همه).
نردبان k: 6 → 10 → 15 → 25 → همه
از سخت‌گیرانه شروع می‌کنیم؛ اگر جواب نشد، k را بزرگ‌تر می‌کنیم.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.geometry import haversine_m
from app.models import NamedPoint

# مقادیر k که به ترتیب امتحان می‌شوند
NEAR_K_LADDER: tuple[int, ...] = (6, 10, 15, 25)


@dataclass(frozen=True)
class NearConstraints:
    """
    نتیجه Near:
    allowed[مسافر] = مجموعه راننده‌های مجاز برای او
    k_used = همان k که استفاده شد
    """

    allowed: dict[str, frozenset[str]]
    k_used: int


def nearest_driver_ids(
    passenger: NamedPoint,
    drivers: list[NamedPoint],
    k: int,
) -> list[str]:
    """تا k تا از نزدیک‌ترین راننده‌ها به این مسافر (با Haversine)."""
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
    """برای همه مسافرها، مجموعه راننده‌های مجاز را با یک k مشخص می‌سازد."""
    n_drivers = len(drivers)
    effective_k = min(k, n_drivers)
    allowed: dict[str, frozenset[str]] = {}
    for p in passengers:
        ids = nearest_driver_ids(p, drivers, effective_k)
        allowed[p.id] = frozenset(ids)
    return NearConstraints(allowed=allowed, k_used=effective_k)


def near_k_candidates(n_drivers: int) -> list[int]:
    """لیست kهایی که باید امتحان شوند؛ در پایان اگر لازم همه راننده‌ها."""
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
