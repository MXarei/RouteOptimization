"""
Matching / Feasibility = چک قبلی شدنی‌بودن

سؤال: با قانون Near و ظرفیت ۳، آیا اصلاً همه مسافرها جا می‌شوند؟
اینجا دنبال کوتاه‌ترین مسیر نیستیم؛ فقط بله/خیر.

ترتیب درست: اول Near ساخته شود، بعد این چک اجرا شود.
اگر نشدنی بود، OR-Tools را صدا نمی‌زنیم و k را بزرگ‌تر می‌کنیم.
"""

from __future__ import annotations

from collections import defaultdict

from app.domain.near import NearConstraints

CAPACITY = 3


def matching_feasible(near: NearConstraints, capacity: int = CAPACITY) -> bool:
    """
    شدنی‌بودن تخصیص را چک می‌کند.

    روش:
    1) حریصانه: مسافری که کمترین گزینه را دارد زودتر جا می‌گیرد
       و به خلوت‌ترین رانندهٔ مجاز می‌رود.
    2) اگر گیر کرد: پس‌گرد (backtracking) روی باقیمانده.
    """
    allowed = {pid: set(dids) for pid, dids in near.allowed.items()}
    if not allowed:
        return True

    drivers = sorted({d for s in allowed.values() for d in s})
    if not drivers:
        return False

    load: dict[str, int] = {d: 0 for d in drivers}
    assignment: dict[str, str] = {}

    # مسیر سریع: greedy
    pending = set(allowed.keys())
    while pending:
        options = {
            pid: {d for d in allowed[pid] if load[d] < capacity}
            for pid in pending
        }
        if any(len(opts) == 0 for opts in options.values()):
            # گیر کردیم → پس‌گرد
            return _backtrack(list(pending), allowed, load, capacity)

        # سخت‌ترین مسافر (کمترین گزینه)
        pid = min(pending, key=lambda p: (len(options[p]), p))
        # خلوت‌ترین راننده بین گزینه‌ها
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
    """پس‌گرد: چند چیدمان مختلف را امتحان می‌کند تا ببیند جا می‌شود یا نه."""
    if not passengers:
        return True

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
    """چند مسافر هر راننده را در مجموعه Near خودشان دارند (آمار کمکی)."""
    counts: dict[str, int] = defaultdict(int)
    for dids in near.allowed.values():
        for d in dids:
            counts[d] += 1
    return dict(counts)
