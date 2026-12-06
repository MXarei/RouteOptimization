"""
تخصیص یک‌به‌یک اتوبوس به ایستگاه با کمینه‌کردن مجموع فاصله.
هزینه = خانهٔ اتوبوس → ایستگاه + ایستگاه → مقصد.
"""

from __future__ import annotations

from ortools.sat.python import cp_model

from app.domain.bus_cluster import PassengerCluster
from app.domain.geometry import approximate_road_m
from app.models import LatLng, NamedPoint


def assign_buses_to_clusters(
    buses: list[NamedPoint],
    clusters: list[PassengerCluster],
    destination: LatLng,
) -> list[int | None]:
    """
    برای هر خوشه، اندیس اتوبوس تخصیص‌یافته را برمی‌گرداند.
    طول خروجی = len(clusters). مقدار None یعنی تخصیص نشد (نباید رخ دهد اگر |B|≥|C|).
    """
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

    model = cp_model.CpModel()
    x = {(b, c): model.NewBoolVar(f"x_{b}_{c}") for b in range(n_b) for c in range(n_c)}

    for c in range(n_c):
        model.Add(sum(x[b, c] for b in range(n_b)) == 1)
    for b in range(n_b):
        model.Add(sum(x[b, c] for c in range(n_c)) <= 1)

    model.Minimize(sum(cost[b][c] * x[b, c] for b in range(n_b) for c in range(n_c)))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 10.0
    status = solver.Solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return _greedy(cost)

    assignment: list[int | None] = [None] * n_c
    for b in range(n_b):
        for c in range(n_c):
            if solver.Value(x[b, c]):
                assignment[c] = b
    return assignment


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
