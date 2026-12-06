"""
خوشه‌بندی مسافر اتوبوس با سقف ظرفیت.

k ≈ ceil(n / capacity) تا n_buses؛ هر خوشه ≤ capacity.
فاصله: Haversine؛ چند restart و انتخاب بهترین امتیاز درون‌خوشه‌ای.
ایستگاه موقت = medoid؛ snap نهایی روی جاده در سرویس optimize انجام می‌شود.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from app.domain.geometry import EARTH_RADIUS_M, approximate_road_m, haversine_m
from app.models import BUS_CAPACITY, LatLng, NamedPoint

CLUSTER_RESTARTS = 5


@dataclass(frozen=True)
class PassengerCluster:
    passenger_indices: list[int]
    station_lat: float
    station_lng: float
    station_passenger_index: int


def _haversine_matrix_m(
    lat: np.ndarray,
    lng: np.ndarray,
    clat: np.ndarray,
    clng: np.ndarray,
) -> np.ndarray:
    """فاصلهٔ هاورساین (متر)؛ شکل (n, k)."""
    lat_r = np.radians(lat[:, None])
    lng_r = np.radians(lng[:, None])
    clat_r = np.radians(clat[None, :])
    clng_r = np.radians(clng[None, :])
    d_phi = clat_r - lat_r
    d_lambda = clng_r - lng_r
    a = (
        np.sin(d_phi / 2) ** 2
        + np.cos(lat_r) * np.cos(clat_r) * np.sin(d_lambda / 2) ** 2
    )
    c = 2 * np.arctan2(np.sqrt(a), np.sqrt(1 - a))
    return EARTH_RADIUS_M * c


def _init_centers(coords: np.ndarray, k: int, rng: np.random.Generator) -> np.ndarray:
    """k-means++ سبک برای مراکز اولیه."""
    n = coords.shape[0]
    k = min(k, n)
    lat = coords[:, 0]
    lng = coords[:, 1]
    centers = np.empty((k, coords.shape[1]), dtype=np.float64)
    first = int(rng.integers(0, n))
    centers[0] = coords[first]
    closest = _haversine_matrix_m(lat, lng, centers[0:1, 0], centers[0:1, 1])[:, 0] ** 2
    for j in range(1, k):
        total = float(closest.sum())
        if total <= 0:
            centers[j] = coords[int(rng.integers(0, n))]
        else:
            probs = closest / total
            idx = int(rng.choice(n, p=probs))
            centers[j] = coords[idx]
        d2 = _haversine_matrix_m(lat, lng, centers[j : j + 1, 0], centers[j : j + 1, 1])[
            :, 0
        ] ** 2
        closest = np.minimum(closest, d2)
    return centers


def _capacitated_assign(
    coords: np.ndarray,
    centers: np.ndarray,
    capacity: int,
) -> np.ndarray | None:
    """
    هر نقطه را به نزدیک‌ترین مرکز با ظرفیت خالی بده.
    ترتیب: نقاطی که اختلاف فاصلهٔ اول/دوم‌شان کم است زودتر (regret).
    """
    n = coords.shape[0]
    k = centers.shape[0]
    if k * capacity < n:
        return None

    lat = coords[:, 0]
    lng = coords[:, 1]
    d2 = _haversine_matrix_m(lat, lng, centers[:, 0], centers[:, 1]) ** 2
    part = np.partition(d2, 1, axis=1) if k > 1 else d2
    if k > 1:
        regret = part[:, 1] - part[:, 0]
    else:
        regret = np.zeros(n, dtype=np.float64)
    order = np.argsort(-regret)

    labels = np.full(n, -1, dtype=np.int32)
    counts = np.zeros(k, dtype=np.int32)

    for i in order.tolist():
        prefs = np.argsort(d2[i])
        placed = False
        for j in prefs.tolist():
            if counts[j] < capacity:
                labels[i] = j
                counts[j] += 1
                placed = True
                break
        if not placed:
            return None
    return labels


def _capacitated_kmeans(
    coords: np.ndarray,
    k: int,
    capacity: int,
    rng: np.random.Generator,
    iters: int = 30,
) -> list[list[int]] | None:
    """k-means با سقف ظرفیت؛ None اگر جا نشود."""
    n = coords.shape[0]
    k = min(k, n)
    if k < 1 or k * capacity < n:
        return None

    centers = _init_centers(coords, k, rng)
    labels: np.ndarray | None = None

    for _ in range(iters):
        labels = _capacitated_assign(coords, centers, capacity)
        if labels is None:
            return None
        new_centers = centers.copy()
        for j in range(k):
            members = coords[labels == j]
            if len(members) == 0:
                new_centers[j] = coords[int(rng.integers(0, n))]
            else:
                new_centers[j] = members.mean(axis=0)
        if np.allclose(new_centers, centers):
            break
        centers = new_centers

    if labels is None:
        return None

    groups: list[list[int]] = [[] for _ in range(k)]
    for i, lab in enumerate(labels.tolist()):
        groups[lab].append(i)
    return [g for g in groups if g]


def _medoid(indices: list[int], passengers: list[NamedPoint]) -> int:
    """شاخص مسافری که مجموع فاصله به بقیه کمینه است."""
    if len(indices) == 1:
        return indices[0]
    best = indices[0]
    best_sum = float("inf")
    for i in indices:
        pi = passengers[i]
        s = 0.0
        for j in indices:
            if i == j:
                continue
            pj = passengers[j]
            s += haversine_m(pi.lat, pi.lng, pj.lat, pj.lng)
        if s < best_sum:
            best_sum = s
            best = i
    return best


def _score_groups(groups: list[list[int]], passengers: list[NamedPoint]) -> float:
    total = 0.0
    for g in groups:
        med = _medoid(g, passengers)
        pm = passengers[med]
        for i in g:
            if i == med:
                continue
            pi = passengers[i]
            total += haversine_m(pi.lat, pi.lng, pm.lat, pm.lng)
    return total


def _cluster_groups_for_seed(
    coords: np.ndarray,
    k: int,
    k_min: int,
    capacity: int,
    rng: np.random.Generator,
) -> list[list[int]] | None:
    groups = _capacitated_kmeans(coords, k, capacity, rng)
    if groups is None and k > k_min:
        groups = _capacitated_kmeans(coords, k_min, capacity, rng)
    return groups


def cluster_passengers(
    passengers: list[NamedPoint],
    n_buses: int,
    capacity: int = BUS_CAPACITY,
    seed: int = 42,
) -> list[PassengerCluster] | None:
    """
    خوشه‌بندی با سقف ظرفیت.
    None یعنی با تعداد اتوبوس موجود جا نمی‌شود.
    """
    n = len(passengers)
    if n < 1 or n_buses < 1:
        return None
    if n > capacity * n_buses:
        return None

    k_min = max(1, math.ceil(n / capacity))
    k = min(n_buses, n)

    coords = np.array([[p.lat, p.lng] for p in passengers], dtype=np.float64)

    best_groups: list[list[int]] | None = None
    best_score = float("inf")
    for offset in range(CLUSTER_RESTARTS):
        rng = np.random.default_rng(seed + offset)
        groups = _cluster_groups_for_seed(coords, k, k_min, capacity, rng)
        if groups is None:
            continue
        if len(groups) > n_buses:
            continue
        if any(len(g) > capacity for g in groups):
            continue
        score = _score_groups(groups, passengers)
        if score < best_score:
            best_score = score
            best_groups = groups

    if best_groups is None:
        return None

    clusters: list[PassengerCluster] = []
    for g in best_groups:
        med = _medoid(g, passengers)
        pm = passengers[med]
        clusters.append(
            PassengerCluster(
                passenger_indices=sorted(g),
                station_lat=pm.lat,
                station_lng=pm.lng,
                station_passenger_index=med,
            )
        )
    return clusters


def station_candidates(
    indices: list[int],
    passengers: list[NamedPoint],
) -> list[LatLng]:
    """کاندیدهای ایستگاه: medoid، میانگین جغرافیایی، تا ۳ medoid بعدی."""
    if not indices:
        return []

    scored: list[tuple[float, int]] = []
    for i in indices:
        pi = passengers[i]
        s = 0.0
        for j in indices:
            if i == j:
                continue
            pj = passengers[j]
            s += haversine_m(pi.lat, pi.lng, pj.lat, pj.lng)
        scored.append((s, i))
    scored.sort(key=lambda t: t[0])

    out: list[LatLng] = []
    seen: set[tuple[float, float]] = set()

    def _add(lat: float, lng: float) -> None:
        key = (round(lat, 7), round(lng, 7))
        if key in seen:
            return
        seen.add(key)
        out.append(LatLng(lat=lat, lng=lng))

    med_idx = scored[0][1]
    pm = passengers[med_idx]
    _add(pm.lat, pm.lng)

    mean_lat = sum(passengers[i].lat for i in indices) / len(indices)
    mean_lng = sum(passengers[i].lng for i in indices) / len(indices)
    _add(mean_lat, mean_lng)

    for _, idx in scored[1:4]:
        p = passengers[idx]
        _add(p.lat, p.lng)

    return out


def score_station_access(
    station: LatLng,
    indices: list[int],
    passengers: list[NamedPoint],
) -> float:
    return sum(
        approximate_road_m(
            passengers[i].lat, passengers[i].lng, station.lat, station.lng
        )
        for i in indices
    )


def choose_best_station(
    candidates: list[LatLng],
    snapped: list[LatLng | None],
    indices: list[int],
    passengers: list[NamedPoint],
    fallback: LatLng,
) -> tuple[LatLng, bool]:
    """بین snapedها کمینه‌دسترسی را بگزین؛ اگر هیچ‌کدام snap نشد → fallback."""
    if len(candidates) != len(snapped):
        raise ValueError("candidates and snapped must have the same length")

    best: LatLng | None = None
    best_score = float("inf")
    for snap in snapped:
        if snap is None:
            continue
        s = score_station_access(snap, indices, passengers)
        if s < best_score:
            best_score = s
            best = snap
    if best is None:
        return fallback, False
    return best, True