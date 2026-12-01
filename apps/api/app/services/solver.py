"""Google OR-Tools Multi-Depot VRP with capacity=3 and hard near constraints."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from app.domain.near import NearConstraints
from app.models import LatLng, NamedPoint

logger = logging.getLogger(__name__)

CAPACITY = 3


@dataclass
class SolverRoute:
    driver_index: int
    passenger_indices: list[int]  # indices into passengers list (visit order)
    distance_m: float


@dataclass
class SolverResult:
    routes: list[SolverRoute]
    objective_m: float
    status: str  # "ok" | "infeasible"


def _to_int_cost(meters: float) -> int:
    return max(0, int(round(meters)))


def solve_mdvrp(
    drivers: list[NamedPoint],
    passengers: list[NamedPoint],
    destination: LatLng,
    distance_m: list[list[float]],
    near: NearConstraints,
    time_limit_sec: int | None = None,
) -> SolverResult:
    """
    Multi-depot VRP:
      nodes: [driver0..driverN-1, passenger0..passengerM-1, destination]
      starts = driver indices
      ends   = destination index for every vehicle
      capacity demand 1 for passengers; vehicle capacity <= 3
      fewer than 3 passengers per vehicle is allowed
      hard near via VehicleVar.SetValues
      First solution: PATH_CHEAPEST_ARC
      Metaheuristic: GUIDED_LOCAL_SEARCH
    """
    del destination  # coordinates already baked into distance matrix
    n_d = len(drivers)
    n_p = len(passengers)
    if n_p < 1 or n_p > CAPACITY * n_d:
        return SolverResult(routes=[], objective_m=0.0, status="infeasible")
    if len(distance_m) != n_d + n_p + 1:
        raise ValueError("distance matrix size mismatch")

    dest_index = n_d + n_p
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

    # Hard near assignment: restrict which vehicle may visit each passenger.
    # Use VehicleVar.SetValues — SetAllowedVehiclesForIndex breaks on some
    # OR-Tools 9.15 Python wheels (SWIG vector<int64_t> binding).
    for p_idx, passenger in enumerate(passengers):
        node = n_d + p_idx
        index = manager.NodeToIndex(node)
        allowed_vehicles = [
            int(v)
            for v in range(n_d)
            if drivers[v].id in near.allowed[passenger.id]
        ]
        if not allowed_vehicles:
            return SolverResult(routes=[], objective_m=0.0, status="infeasible")
        routing.VehicleVar(index).SetValues(allowed_vehicles)

    limit = time_limit_sec
    if limit is None:
        limit = int(os.getenv("SOLVER_TIME_LIMIT_SEC", "30"))

    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = (
        routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    )
    params.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    )
    params.time_limit.FromSeconds(max(1, limit))

    solution = routing.SolveWithParameters(params)
    if solution is None:
        logger.info("OR-Tools found no solution")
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
        logger.warning("Solution exceeds capacity=3")
        return SolverResult(routes=[], objective_m=0.0, status="infeasible")

    covered = sorted(i for r in routes for i in r.passenger_indices)
    if covered != list(range(n_p)):
        logger.warning("Solution does not cover all passengers")
        return SolverResult(routes=[], objective_m=0.0, status="infeasible")

    return SolverResult(routes=routes, objective_m=total, status="ok")


solve = solve_mdvrp
