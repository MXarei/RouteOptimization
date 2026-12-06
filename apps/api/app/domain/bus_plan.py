"""Later-solve: assign / add / remove against locked station coordinates."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.domain.bus_stations import order_stations_toward_destination
from app.domain.geometry import haversine_m
from app.models import (
    BUS_CAPACITY,
    BUS_EMPTY_STATION_KEEP_M,
    BUS_MAX_STATIONS,
    BUS_NEW_STATION_MIN_M,
    BusStation,
    LatLng,
    NamedPoint,
)

SnapFn = Callable[[float, float], Awaitable[tuple[LatLng, str] | None]]


@dataclass
class PlanUpdate:
    stations: list[BusStation]
    added_ids: list[str]
    removed_ids: list[str]
    far_unplaced: list[str]


def _next_station_id(stations: list[BusStation]) -> str:
    best = 0
    for s in stations:
        raw = s.id
        if raw.startswith("s") and raw[1:].isdigit():
            best = max(best, int(raw[1:]))
        elif raw.isdigit():
            best = max(best, int(raw))
    return f"s{best + 1}"


def _copy_locked(locked: list[BusStation]) -> list[BusStation]:
    out: list[BusStation] = []
    for s in locked:
        out.append(
            BusStation(
                id=s.id,
                lat=s.lat,
                lng=s.lng,
                passenger_ids=[],
                bus_id=s.bus_id,
                on_arterial=s.on_arterial,
                landmark_kind=s.landmark_kind,
            )
        )
    return out


def _assign_passengers(
    stations: list[BusStation],
    passengers: list[NamedPoint],
    buses: list[NamedPoint],
) -> list[str]:
    """Nearest station whose bus still has a spare seat. Returns unplaced ids."""
    cap = {b.id: 0 for b in buses}
    for s in stations:
        s.passenger_ids = []
    unplaced: list[str] = []
    for p in passengers:
        scored = sorted(
            stations, key=lambda s: haversine_m(p.lat, p.lng, s.lat, s.lng)
        )
        placed = False
        for s in scored:
            bid = s.bus_id
            if bid is None or bid not in cap:
                continue
            if cap[bid] >= BUS_CAPACITY:
                continue
            s.passenger_ids.append(p.id)
            cap[bid] += 1
            placed = True
            break
        if not placed:
            unplaced.append(p.id)
    return unplaced


def _station_count_by_bus(stations: list[BusStation]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for s in stations:
        if s.bus_id:
            counts[s.bus_id] = counts.get(s.bus_id, 0) + 1
    return counts


def _seats_used(stations: list[BusStation], bus_id: str) -> int:
    return sum(len(s.passenger_ids) for s in stations if s.bus_id == bus_id)


def _reorder_bus_stations(stations: list[BusStation], destination: LatLng) -> None:
    by_bus: dict[str, list[int]] = {}
    for i, s in enumerate(stations):
        if not s.bus_id:
            continue
        by_bus.setdefault(s.bus_id, []).append(i)
    new_order: list[BusStation] = []
    used: set[int] = set()
    for _bid, idxs in by_bus.items():
        pts = [LatLng(lat=stations[i].lat, lng=stations[i].lng) for i in idxs]
        order = order_stations_toward_destination(pts, destination)
        for j in order:
            new_order.append(stations[idxs[j]])
            used.add(idxs[j])
    for i, s in enumerate(stations):
        if i not in used:
            new_order.append(s)
    stations[:] = new_order


def _far_passengers(
    stations: list[BusStation],
    passengers: list[NamedPoint],
) -> list[NamedPoint]:
    by_st: dict[str, BusStation] = {}
    for s in stations:
        for pid in s.passenger_ids:
            by_st[pid] = s
    far: list[NamedPoint] = []
    for p in passengers:
        st = by_st.get(p.id)
        if st is None:
            far.append(p)
            continue
        if haversine_m(p.lat, p.lng, st.lat, st.lng) > BUS_NEW_STATION_MIN_M:
            far.append(p)
    return far


def _choose_bus_for_new(
    stations: list[BusStation],
    buses: list[NamedPoint],
    near_station: BusStation | None,
) -> str | None:
    counts = _station_count_by_bus(stations)
    preferred: list[str] = []
    if near_station and near_station.bus_id:
        preferred.append(near_station.bus_id)
    preferred.extend(b.id for b in buses if b.id not in preferred)
    for bid in preferred:
        if counts.get(bid, 0) >= BUS_MAX_STATIONS:
            continue
        if _seats_used(stations, bid) >= BUS_CAPACITY:
            continue
        return bid
    return None


async def apply_locked_plan(
    buses: list[NamedPoint],
    passengers: list[NamedPoint],
    locked: list[BusStation],
    destination: LatLng,
    *,
    snap_fn: SnapFn,
) -> PlanUpdate:
    stations = _copy_locked(locked)
    added: list[str] = []
    removed: list[str] = []
    if not stations:
        return PlanUpdate(stations=[], added_ids=[], removed_ids=[], far_unplaced=[p.id for p in passengers])

    _assign_passengers(stations, passengers, buses)

    attempted: set[str] = set()
    for p in _far_passengers(stations, passengers):
        if p.id in attempted:
            continue
        attempted.add(p.id)
        nearest = min(
            stations,
            key=lambda s: haversine_m(p.lat, p.lng, s.lat, s.lng),
        )
        bid = _choose_bus_for_new(stations, buses, nearest)
        if bid is None:
            continue
        hit = await snap_fn(p.lat, p.lng)
        if hit is None:
            continue
        pt, kind = hit
        new_id = _next_station_id(stations)
        stations.append(
            BusStation(
                id=new_id,
                lat=pt.lat,
                lng=pt.lng,
                passenger_ids=[],
                bus_id=bid,
                on_arterial=True,
                landmark_kind=kind,  # type: ignore[arg-type]
            )
        )
        added.append(new_id)
        _assign_passengers(stations, passengers, buses)

    keep: list[BusStation] = []
    for s in stations:
        if s.passenger_ids:
            keep.append(s)
            continue
        nearby = any(
            haversine_m(p.lat, p.lng, s.lat, s.lng) < BUS_EMPTY_STATION_KEEP_M
            for p in passengers
        )
        if nearby:
            keep.append(s)
        else:
            removed.append(s.id)
    stations = keep
    _assign_passengers(stations, passengers, buses)
    _reorder_bus_stations(stations, destination)

    far_ids = [p.id for p in _far_passengers(stations, passengers)]
    # still on a station but far, or unplaced
    assigned = {pid for s in stations for pid in s.passenger_ids}
    for p in passengers:
        if p.id not in assigned and p.id not in far_ids:
            far_ids.append(p.id)
    return PlanUpdate(
        stations=stations,
        added_ids=added,
        removed_ids=removed,
        far_unplaced=far_ids,
    )
