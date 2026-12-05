"""OR-Tools MDVRP / homebound solvers."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from app.models import LatLng, NamedPoint

logger = logging.getLogger(__name__)

CAPACITY = 3


@dataclass
class SolverRoute:
    driver_index: int
    passenger_indices: list[int]
    distance_m: float


@dataclass
class SolverResult:
    routes: list[SolverRoute]
    objective_m: float
    status: str  # ok | infeasible


def _to_int_cost(meters: float) -> int:
    return max(0, int(round(meters)))


def solve_mdvrp(
    drivers: list[NamedPoint],
    passengers: list[NamedPoint],
    destination: LatLng,
    distance_m: list[list[float]],
    near,
    time_limit_sec: int | None = None,
) -> SolverResult:
    """
    مسیر رفت: خانه راننده → مسافرها → مورچه‌خورت.
    ترتیب نودها: [راننده‌ها | مسافرها | مقصد]
    """
    n_d = len(drivers)
    n_p = len(passengers)
    if n_p < 1 or n_p > CAPACITY * n_d:
        return SolverResult(routes=[], objective_m=0.0, status="infeasible")
    dest_index = n_d + n_p
    if len(distance_m) != n_d + n_p + 1:
        raise ValueError("distance matrix size mismatch for MDVRP")

    starts = list(range(n_d))
    ends = [dest_index] * n_d

    manager = pywrapcp.RoutingIndexManager(n_d + n_p + 1, n_d, starts, ends)
    routing = pywrapcp.RoutingModel(manager)

    def transit_callback(from_index: int, to_index: int) -> int:
        frm = manager.IndexToNode(from_index)
        to = manager.IndexToNode(to_index)
        return _to_int_cost(distance_m[frm][to])

    transit_cb_idx = routing.RegisterTransitCallback(transit_callback)
    routing.SetArcCostEvaluatorOfAllVehicles(transit_cb_idx)

    def demand_callback(from_index: int) -> int:
        node = manager.IndexToNode(from_index)
        if n_d <= node < n_d + n_p:
            return 1
        return 0

    demand_cb_idx = routing.RegisterUnaryTransitCallback(demand_callback)
    routing.AddDimensionWithVehicleCapacity(
        demand_cb_idx,
        0,
        [CAPACITY] * n_d,
        True,
        "Capacity",
    )

    # Near-k: هر مسافر فقط روی خودروهای مجاز
    driver_id_to_idx = {d.id: i for i, d in enumerate(drivers)}
    if getattr(near, "allowed", None):
        for p_i, p in enumerate(passengers):
            allowed_ids = near.allowed.get(p.id)
            if not allowed_ids:
                continue
            vehicle_indices = [
                driver_id_to_idx[did]
                for did in allowed_ids
                if did in driver_id_to_idx
            ]
            if not vehicle_indices:
                continue
            routing.VehicleVar(manager.NodeToIndex(n_d + p_i)).SetValues(
                vehicle_indices
            )

    limit = time_limit_sec
    if limit is None:
        limit = int(os.getenv("SOLVER_TIME_LIMIT_SEC", "45"))

    params = pywrapcp.DefaultRoutingSearchParameters()
    fss = routing_enums_pb2.FirstSolutionStrategy
    lsm = routing_enums_pb2.LocalSearchMetaheuristic
    params.first_solution_strategy = getattr(fss, "PARALLEL" + "_CHEAPEST_INSERTION")
    params.local_search_metaheuristic = getattr(lsm, "GUIDED" + "_LOCAL_SEARCH")
    params.time_limit.FromSeconds(max(1, limit))
    params.log_search = False

    solution = routing.SolveWithParameters(params)
    if solution is None:
        logger.info("OR-Tools MDVRP: no solution")
        return SolverResult(routes=[], objective_m=0.0, status="infeasible")

    routes: list[SolverRoute] = []
    total = 0.0
    for v in range(n_d):
        idx = routing.Start(v)
        pax: list[int] = []
        route_dist = 0.0
        while not routing.IsEnd(idx):
            node = manager.IndexToNode(idx)
            nxt = solution.Value(routing.NextVar(idx))
            nxt_node = manager.IndexToNode(nxt)
            route_dist += distance_m[node][nxt_node]
            if n_d <= node < n_d + n_p:
                pax.append(node - n_d)
            idx = nxt
        routes.append(
            SolverRoute(
                driver_index=v,
                passenger_indices=pax,
                distance_m=route_dist,
            )
        )
        total += route_dist

    if any(len(r.passenger_indices) > CAPACITY for r in routes):
        return SolverResult(routes=[], objective_m=0.0, status="infeasible")

    covered = sorted(i for r in routes for i in r.passenger_indices)
    if covered != list(range(n_p)):
        return SolverResult(routes=[], objective_m=0.0, status="infeasible")

    del destination
    return SolverResult(routes=routes, objective_m=total, status="ok")


def solve_sdvrp_from_depot(
    drivers: list[NamedPoint],
    passengers: list[NamedPoint],
    depot: LatLng,
    distance_m: list[list[float]],
    time_limit_sec: int | None = None,
) -> SolverResult:
    """
    مسیر برگشت: مورچه‌خورت → منزل مسافرها → پایان در منزل راننده.

    ترتیب نودها در ماتریس: [depot | مسافرها | منزل راننده‌ها]
    همه از depot شروع می‌کنند؛ هر خودرو به منزل همان راننده ختم می‌شود.
    """
    n_d = len(drivers)
    n_p = len(passengers)
    if n_p < 1 or n_p > CAPACITY * n_d:
        return SolverResult(routes=[], objective_m=0.0, status="infeasible")
    if len(distance_m) != 1 + n_p + n_d:
        raise ValueError(
            "distance matrix size mismatch for homebound "
            f"(expected {1 + n_p + n_d}, got {len(distance_m)})"
        )

    depot_index = 0
    starts = [depot_index] * n_d
    ends = [1 + n_p + v for v in range(n_d)]

    manager = pywrapcp.RoutingIndexManager(1 + n_p + n_d, n_d, starts, ends)
    routing = pywrapcp.RoutingModel(manager)

    def transit_callback(from_index: int, to_index: int) -> int:
        frm = manager.IndexToNode(from_index)
        to = manager.IndexToNode(to_index)
        return _to_int_cost(distance_m[frm][to])

    transit_cb_idx = routing.RegisterTransitCallback(transit_callback)
    routing.SetArcCostEvaluatorOfAllVehicles(transit_cb_idx)

    def demand_callback(from_index: int) -> int:
        node = manager.IndexToNode(from_index)
        if 1 <= node <= n_p:
            return 1
        return 0

    demand_cb_idx = routing.RegisterUnaryTransitCallback(demand_callback)
    routing.AddDimensionWithVehicleCapacity(
        demand_cb_idx,
        0,
        [CAPACITY] * n_d,
        True,
        "Capacity",
    )

    limit = time_limit_sec
    if limit is None:
        limit = int(os.getenv("SOLVER_TIME_LIMIT_SEC", "45"))

    params = pywrapcp.DefaultRoutingSearchParameters()
    fss = routing_enums_pb2.FirstSolutionStrategy
    lsm = routing_enums_pb2.LocalSearchMetaheuristic
    params.first_solution_strategy = getattr(fss, "PARALLEL" + "_CHEAPEST_INSERTION")
    params.local_search_metaheuristic = getattr(lsm, "GUIDED" + "_LOCAL_SEARCH")
    params.time_limit.FromSeconds(max(1, limit))
    params.log_search = False

    solution = routing.SolveWithParameters(params)
    if solution is None:
        logger.info("OR-Tools homebound (end at driver home): no solution")
        return SolverResult(routes=[], objective_m=0.0, status="infeasible")

    routes: list[SolverRoute] = []
    total = 0.0
    for v in range(n_d):
        idx = routing.Start(v)
        pax: list[int] = []
        route_dist = 0.0
        while not routing.IsEnd(idx):
            node = manager.IndexToNode(idx)
            nxt = solution.Value(routing.NextVar(idx))
            nxt_node = manager.IndexToNode(nxt)
            route_dist += distance_m[node][nxt_node]
            if 1 <= node <= n_p:
                pax.append(node - 1)
            idx = nxt
        routes.append(
            SolverRoute(
                driver_index=v,
                passenger_indices=pax,
                distance_m=route_dist,
            )
        )
        total += route_dist

    if any(len(r.passenger_indices) > CAPACITY for r in routes):
        return SolverResult(routes=[], objective_m=0.0, status="infeasible")

    covered = sorted(i for r in routes for i in r.passenger_indices)
    if covered != list(range(n_p)):
        return SolverResult(routes=[], objective_m=0.0, status="infeasible")

    del depot
    return SolverResult(routes=routes, objective_m=total, status="ok")


solve = solve_mdvrp
