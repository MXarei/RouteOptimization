"""
Shortest path for buses on the arterial / main-street graph only.

Never routes through residential alleys. If endpoints are disconnected on
the main-street network, returns None (no OSRM alley fallback).
"""

from __future__ import annotations

import heapq
from typing import Hashable

from app.domain.geometry import haversine_m
from app.models import LatLng
from app.services import arterial as arterial_mod

SNAP_RADIUS_M = 250.0
JOIN_RADIUS_M = 18.0

NodeId = Hashable

_graph_cache: dict[str, object] | None = None


def clear_arterial_route_cache() -> None:
    global _graph_cache
    _graph_cache = None


def _nk(lat: float, lng: float) -> tuple[float, float]:
    return (round(lat, 6), round(lng, 6))


def _build_graph() -> tuple[
    dict[NodeId, LatLng],
    dict[NodeId, list[tuple[NodeId, float]]],
]:
    nodes: dict[NodeId, LatLng] = {}
    adj: dict[NodeId, list[tuple[NodeId, float]]] = {}

    def add_node(lat: float, lng: float) -> NodeId:
        k = _nk(lat, lng)
        if k not in nodes:
            nodes[k] = LatLng(lat=lat, lng=lng)
            adj[k] = []
        return k

    def add_edge(a: NodeId, b: NodeId, w: float) -> None:
        if a == b or w <= 0:
            return
        adj.setdefault(a, []).append((b, w))
        adj.setdefault(b, []).append((a, w))

    for coords in arterial_mod.load_arterial_segments():
        if len(coords) < 2:
            continue
        keys = [add_node(lat, lng) for lat, lng in coords]
        for i in range(len(keys) - 1):
            a, b = keys[i], keys[i + 1]
            pa, pb = nodes[a], nodes[b]
            add_edge(a, b, haversine_m(pa.lat, pa.lng, pb.lat, pb.lng))

    keys = list(nodes.keys())
    for i, ka in enumerate(keys):
        pa = nodes[ka]
        for kb in keys[i + 1 :]:
            pb = nodes[kb]
            d = haversine_m(pa.lat, pa.lng, pb.lat, pb.lng)
            if 0 < d <= JOIN_RADIUS_M:
                add_edge(ka, kb, d)

    return nodes, adj


def _get_graph() -> tuple[
    dict[NodeId, LatLng],
    dict[NodeId, list[tuple[NodeId, float]]],
]:
    global _graph_cache
    path = arterial_mod._resolve_arterial_path()  # noqa: SLF001
    key = str(path.resolve()) if path.exists() else str(path)
    if _graph_cache is not None and _graph_cache.get("key") == key:
        return _graph_cache["nodes"], _graph_cache["adj"]  # type: ignore[return-value]
    nodes, adj = _build_graph()
    _graph_cache = {"key": key, "nodes": nodes, "adj": adj}
    return nodes, adj


def _project_to_nearest_segment(
    lat: float, lng: float
) -> tuple[LatLng, NodeId, NodeId, float] | None:
    best: tuple[LatLng, NodeId, NodeId, float] | None = None
    best_d = float("inf")
    for coords in arterial_mod.load_arterial_segments():
        if len(coords) < 2:
            continue
        for i in range(len(coords) - 1):
            a_lat, a_lng = coords[i]
            b_lat, b_lng = coords[i + 1]
            proj = arterial_mod._project_point_to_segment(  # noqa: SLF001
                lat, lng, a_lat, a_lng, b_lat, b_lng
            )
            d = arterial_mod._hav_m(lat, lng, proj.lat, proj.lng)  # noqa: SLF001
            if d < best_d:
                best_d = d
                best = (proj, _nk(a_lat, a_lng), _nk(b_lat, b_lng), d)
    if best is None or best[3] > SNAP_RADIUS_M:
        return None
    return best


def _dijkstra(
    adj: dict[NodeId, list[tuple[NodeId, float]]],
    start: NodeId,
    goal: NodeId,
) -> list[NodeId] | None:
    if start not in adj or goal not in adj:
        return None
    if start == goal:
        return [start]
    dist: dict[NodeId, float] = {start: 0.0}
    prev: dict[NodeId, NodeId | None] = {start: None}
    heap: list[tuple[float, int, NodeId]] = [(0.0, 0, start)]
    seq = 0
    while heap:
        d, _, u = heapq.heappop(heap)
        if u == goal:
            break
        if d > dist.get(u, float("inf")):
            continue
        for v, w in adj.get(u, []):
            nd = d + w
            if nd < dist.get(v, float("inf")):
                dist[v] = nd
                prev[v] = u
                seq += 1
                heapq.heappush(heap, (nd, seq, v))
    if goal not in prev:
        return None
    path: list[NodeId] = []
    cur: NodeId | None = goal
    while cur is not None:
        path.append(cur)
        cur = prev.get(cur)
    path.reverse()
    return path if path and path[0] == start else None


def route_on_arterial(a: LatLng, b: LatLng) -> list[LatLng] | None:
    """Polyline on main streets only; None if snap/connectivity fails."""
    nodes, base_adj = _get_graph()
    if not nodes:
        return None

    sa = _project_to_nearest_segment(a.lat, a.lng)
    sb = _project_to_nearest_segment(b.lat, b.lng)
    if sa is None or sb is None:
        return None

    work: dict[NodeId, list[tuple[NodeId, float]]] = {
        k: list(v) for k, v in base_adj.items()
    }
    pos: dict[NodeId, LatLng] = dict(nodes)

    def attach(proj: LatLng, ka: NodeId, kb: NodeId, virt: NodeId) -> NodeId:
        work.setdefault(virt, [])
        pos[virt] = proj
        for end in (ka, kb):
            if end not in nodes:
                continue
            n = nodes[end]
            w = max(0.01, haversine_m(proj.lat, proj.lng, n.lat, n.lng))
            work[virt].append((end, w))
            work.setdefault(end, []).append((virt, w))
        return virt

    start_k = attach(sa[0], sa[1], sa[2], ("virt", "a", round(sa[0].lat, 7), round(sa[0].lng, 7)))
    goal_k = attach(sb[0], sb[1], sb[2], ("virt", "b", round(sb[0].lat, 7), round(sb[0].lng, 7)))

    keys = _dijkstra(work, start_k, goal_k)
    if keys is None:
        return None
    return [pos[k] for k in keys if k in pos]


def route_waypoints_on_arterial(points: list[LatLng]) -> list[LatLng] | None:
    """Concatenate arterial legs. None if any leg cannot stay on main streets."""
    if len(points) < 2:
        return None
    full: list[LatLng] = []
    for i in range(len(points) - 1):
        leg = route_on_arterial(points[i], points[i + 1])
        if leg is None:
            return None
        if not full:
            full.extend(leg)
        else:
            full.extend(leg[1:])
    return full if len(full) >= 2 else None
