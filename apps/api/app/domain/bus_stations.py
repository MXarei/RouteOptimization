"""ساخت چند ایستگاه داخل یک خوشهٔ اتوبوس (حداکثر BUS_MAX_STATIONS)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.domain.geometry import haversine_m
from app.models import BUS_MAX_STATIONS, LatLng, NamedPoint


@dataclass(frozen=True)
class StationSeed:
    lat: float
    lng: float
    passenger_indices: list[int]


def _choose_k(n: int, max_stations: int = BUS_MAX_STATIONS) -> int:
    """پراکنده‌تر: حدوداً هر ۸ مسافر یک ایستگاه، سقف ۵."""
    if n < 1:
        return 0
    return min(max_stations, max(1, (n + 7) // 8), n)


def build_station_seeds(
    indices: list[int],
    passengers: list[NamedPoint],
    *,
    max_stations: int = BUS_MAX_STATIONS,
    seed: int = 0,
) -> list[StationSeed]:
    """k-means سبک روی مسافرهای یک اتوبوس → مراکز ایستگاه خام."""
    if not indices:
        return []
    k = _choose_k(len(indices), max_stations)
    coords = np.array(
        [[passengers[i].lat, passengers[i].lng] for i in indices],
        dtype=np.float64,
    )
    rng = np.random.default_rng(seed)
    # init: sample k points
    pick = rng.choice(len(indices), size=k, replace=False)
    centers = coords[pick].copy()

    labels = np.zeros(len(indices), dtype=np.int32)
    for _ in range(20):
        # assign
        d2 = ((coords[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2)
        labels = np.argmin(d2, axis=1).astype(np.int32)
        new_centers = centers.copy()
        for j in range(k):
            members = coords[labels == j]
            if len(members) == 0:
                new_centers[j] = coords[int(rng.integers(0, len(indices)))]
            else:
                new_centers[j] = members.mean(axis=0)
        if np.allclose(new_centers, centers):
            break
        centers = new_centers

    # drop empty; reassign orphans to nearest kept center
    kept = [j for j in range(k) if np.any(labels == j)]
    if not kept:
        i0 = indices[0]
        p0 = passengers[i0]
        return [StationSeed(lat=p0.lat, lng=p0.lng, passenger_indices=list(indices))]

    centers = centers[kept]
    d2 = ((coords[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2)
    labels = np.argmin(d2, axis=1).astype(np.int32)

    out: list[StationSeed] = []
    for j in range(len(kept)):
        members = [indices[i] for i, lab in enumerate(labels.tolist()) if lab == j]
        if not members:
            continue
        # medoid as seed
        best_i = members[0]
        best_s = float("inf")
        for i in members:
            pi = passengers[i]
            s = 0.0
            for j2 in members:
                if i == j2:
                    continue
                pj = passengers[j2]
                s += haversine_m(pi.lat, pi.lng, pj.lat, pj.lng)
            if s < best_s:
                best_s = s
                best_i = i
        pm = passengers[best_i]
        out.append(
            StationSeed(lat=pm.lat, lng=pm.lng, passenger_indices=sorted(members))
        )
    return out


def order_stations_toward_destination(
    stations: list[LatLng],
    destination: LatLng,
) -> list[int]:
    """اندیس ایستگاه‌ها از دورترین به مقصد تا نزدیک‌ترین (جمع‌آوری به‌سمت مقصد)."""
    scored = [
        (
            haversine_m(s.lat, s.lng, destination.lat, destination.lng),
            i,
        )
        for i, s in enumerate(stations)
    ]
    scored.sort(reverse=True)
    return [i for _, i in scored]


def assign_passengers_to_nearest_station(
    indices: list[int],
    passengers: list[NamedPoint],
    stations: list[LatLng],
) -> list[list[int]]:
    """برای هر ایستگاه، لیست اندیس مسافرهای نزدیک‌تر."""
    groups: list[list[int]] = [[] for _ in stations]
    if not stations:
        return groups
    for i in indices:
        p = passengers[i]
        best_j = 0
        best_d = float("inf")
        for j, s in enumerate(stations):
            d = haversine_m(p.lat, p.lng, s.lat, s.lng)
            if d < best_d:
                best_d = d
                best_j = j
        groups[best_j].append(i)
    return groups
