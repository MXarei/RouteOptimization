"""
تخصیص یک‌به‌یک اتوبوس به خوشه با هزینهٔ وزن‌دار.

هزینهٔ هر جفت (اتوبوس، ایستگاه کاندید):
  2×Σ(مسافر→ایستگاه) + 1×(اتوبوس→ایستگاه) + 1×(ایستگاه→مقصد)
فاصله‌ها یک‌جا و موازی پیش‌محاسبه می‌شوند؛ سپس CP-SAT تخصیص می‌دهد.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from ortools.sat.python import cp_model

from app.domain.bus_cluster import PassengerCluster, station_candidates
from app.domain.geometry import approximate_road_m
from app.models import (
    BUS_WEIGHT_ACCESS,
    BUS_WEIGHT_BUS,
    LatLng,
    NamedPoint,
)

DistFn = Callable[[LatLng, LatLng], Awaitable[float]]


@dataclass(frozen=True)
class ClusterAssignment:
    bus_index: int
    station: LatLng
    snapped: bool


def _greedy(cost: list[list[int]]) -> list[int | None]:
    n_b = len(cost)
    n_c = len(cost[0]) if cost else 0
    used_b: set[int] = set()
    assignment: list[int | None] = [None] * n_c
    pairs = sorted(
        ((cost[b][c], b, c) for b in range(n_b) for c in range(n_c)),
    )
    for _, b, c in pairs:
        if assignment[c] is not None or b in used_b:
            continue
        assignment[c] = b
        used_b.add(b)
        if len(used_b) >= n_c:
            break
    return assignment


def assign_from_cost_matrix(cost: list[list[int]]) -> list[int | None]:
    """تخصیص یک‌به‌یک از روی ماتریس هزینهٔ صحیح (سطر=اتوبوس، ستون=خوشه)."""
    n_b = len(cost)
    n_c = len(cost[0]) if cost else 0
    if n_c == 0:
        return []
    if n_b < n_c:
        return [None] * n_c

    model = cp_model.CpModel()
    x = {(b, c): model.NewBoolVar(f"x_{b}_{c}") for b in range(n_b) for c in range(n_c)}
    for c in range(n_c):
        model.Add(sum(x[b, c] for b in range(n_b)) == 1)
    for b in range(n_b):
        model.Add(sum(x[b, c] for c in range(n_c)) <= 1)
    model.Minimize(sum(cost[b][c] * x[b, c] for b in range(n_b) for c in range(n_c)))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 30.0
    status = solver.Solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return _greedy(cost)

    assignment: list[int | None] = [None] * n_c
    for b in range(n_b):
        for c in range(n_c):
            if solver.Value(x[b, c]):
                assignment[c] = b
    return assignment


def weighted_pair_cost(
    access_sum_m: float,
    bus_to_station_m: float,
    station_to_dest_m: float,
    *,
    w_access: float = BUS_WEIGHT_ACCESS,
    w_bus: float = BUS_WEIGHT_BUS,
) -> float:
    return (
        w_access * access_sum_m
        + w_bus * bus_to_station_m
        + w_bus * station_to_dest_m
    )


def _pair_key(a: LatLng, b: LatLng) -> tuple[float, float, float, float]:
    return (round(a.lat, 6), round(a.lng, 6), round(b.lat, 6), round(b.lng, 6))


async def _approx_dist(a: LatLng, b: LatLng) -> float:
    return approximate_road_m(a.lat, a.lng, b.lat, b.lng)


async def assign_buses_and_stations(
    buses: list[NamedPoint],
    clusters: list[PassengerCluster],
    passengers: list[NamedPoint],
    destination: LatLng,
    *,
    dist_fn: DistFn | None = None,
    snap_fn: Callable[[float, float], Awaitable[LatLng | None]] | None = None,
    prefetch_fn: Callable[
        [list[tuple[LatLng, LatLng]]],
        Awaitable[dict[tuple[float, float, float, float], float]],
    ]
    | None = None,
) -> tuple[list[ClusterAssignment | None], bool]:
    """
    تخصیص همزمان اتوبوس و ایستگاه.
    فاصله‌ها در صورت امکان یک‌جا prefetch می‌شوند (سریع‌تر، همان تابع هدف).
    """
    n_b = len(buses)
    n_c = len(clusters)
    if n_c == 0:
        return [], True
    if n_b < n_c:
        return [None] * n_c, False

    # --- snap کاندیدها (موازی) ---
    station_opts: list[list[tuple[LatLng, bool]]] = []
    for cluster in clusters:
        idxs = cluster.passenger_indices
        cands = station_candidates(idxs, passengers)
        opts: list[tuple[LatLng, bool]] = []
        seen: set[tuple[float, float]] = set()

        async def _snap_one(cand: LatLng) -> tuple[LatLng, bool]:
            if snap_fn is None:
                return cand, False
            snapped_pt = await snap_fn(cand.lat, cand.lng)
            if snapped_pt is None:
                return cand, False
            return snapped_pt, True

        snapped_list = await asyncio.gather(*[_snap_one(c) for c in cands])
        for pt, was_snap in snapped_list:
            key = (round(pt.lat, 7), round(pt.lng, 7))
            if key in seen:
                continue
            seen.add(key)
            opts.append((pt, was_snap))
        # اگر حداقل یک اسنپ روی خیابان اصلی موفق بود، کاندیدهای کوچه را دور بریز.
        arterial_only = [o for o in opts if o[1]]
        if arterial_only:
            opts = arterial_only
        if not opts:
            fb = LatLng(lat=cluster.station_lat, lng=cluster.station_lng)
            opts.append((fb, False))
        station_opts.append(opts)

    dest = destination
    bus_points = [LatLng(lat=b.lat, lng=b.lng) for b in buses]

    # --- جمع‌آوری همه جفت‌های لازم ---
    needed: list[tuple[LatLng, LatLng]] = []
    for c, cluster in enumerate(clusters):
        idxs = cluster.passenger_indices
        for station, _ in station_opts[c]:
            needed.append((station, dest))
            for i in idxs:
                p = passengers[i]
                needed.append((LatLng(lat=p.lat, lng=p.lng), station))
            for bus_ll in bus_points:
                needed.append((bus_ll, station))

    cache: dict[tuple[float, float, float, float], float] = {}
    if prefetch_fn is not None:
        cache = await prefetch_fn(needed)
    elif dist_fn is None:
        # بدون OSRM: فقط تقریبی
        for a, b in needed:
            key = _pair_key(a, b)
            if key in cache:
                continue
            d = approximate_road_m(a.lat, a.lng, b.lat, b.lng)
            cache[key] = d
            cache[_pair_key(b, a)] = d

    async def lookup(a: LatLng, b: LatLng) -> float:
        key = _pair_key(a, b)
        if key in cache:
            return cache[key]
        if dist_fn is not None:
            d = await dist_fn(a, b)
        else:
            d = approximate_road_m(a.lat, a.lng, b.lat, b.lng)
        cache[key] = d
        cache[_pair_key(b, a)] = d
        return d

    # --- access هر (خوشه، ایستگاه) یک‌بار ---
    access_sum: list[list[float]] = []
    for c, cluster in enumerate(clusters):
        idxs = cluster.passenger_indices
        row: list[float] = []
        for station, _ in station_opts[c]:
            s = 0.0
            for i in idxs:
                p = passengers[i]
                s += await lookup(LatLng(lat=p.lat, lng=p.lng), station)
            row.append(s)
        access_sum.append(row)

    best_station: list[list[tuple[LatLng, bool]]] = [
        [(LatLng(lat=0.0, lng=0.0), False) for _ in range(n_c)] for _ in range(n_b)
    ]
    cost: list[list[int]] = [[0 for _ in range(n_c)] for _ in range(n_b)]

    for c in range(n_c):
        for b, bus_ll in enumerate(bus_points):
            best_c = float("inf")
            best_s = station_opts[c][0]
            for s_idx, (station, was_snap) in enumerate(station_opts[c]):
                deadhead = await lookup(bus_ll, station)
                linehaul = await lookup(station, dest)
                total = weighted_pair_cost(
                    access_sum[c][s_idx], deadhead, linehaul
                )
                if total < best_c:
                    best_c = total
                    best_s = (station, was_snap)
            cost[b][c] = int(round(best_c))
            best_station[b][c] = best_s

    bus_of = assign_from_cost_matrix(cost)
    out: list[ClusterAssignment | None] = []
    snap_flags: list[bool] = []
    for c, b_idx in enumerate(bus_of):
        if b_idx is None:
            out.append(None)
            snap_flags.append(False)
            continue
        st, snapped = best_station[b_idx][c]
        out.append(
            ClusterAssignment(bus_index=b_idx, station=st, snapped=snapped)
        )
        snap_flags.append(snapped)
    return out, all(snap_flags) if snap_flags else False


def assign_buses_to_clusters(
    buses: list[NamedPoint],
    clusters: list[PassengerCluster],
    destination: LatLng,
) -> list[int | None]:
    """سازگاری عقب‌رو با فاصله تقریبی و ایستگاه ثابت خوشه."""
    n_b = len(buses)
    n_c = len(clusters)
    if n_c == 0:
        return []
    if n_b < n_c:
        return [None] * n_c

    cost = [
        [
            int(
                round(
                    approximate_road_m(
                        buses[b].lat,
                        buses[b].lng,
                        clusters[c].station_lat,
                        clusters[c].station_lng,
                    )
                    + approximate_road_m(
                        clusters[c].station_lat,
                        clusters[c].station_lng,
                        destination.lat,
                        destination.lng,
                    )
                )
            )
            for c in range(n_c)
        ]
        for b in range(n_b)
    ]
    return assign_from_cost_matrix(cost)
