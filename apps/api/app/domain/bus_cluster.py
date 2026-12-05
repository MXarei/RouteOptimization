"""
خوشه‌بندی مسافر اتوبوس با سقف ظرفیت.

k ≈ ceil(n / capacity) تا n_buses؛ هر خوشه ≤ capacity.
ایستگاه هر خوشه = medoid (یکی از خود مسافرها).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from app.domain.geometry import haversine_m
from app.models import BUS_CAPACITY, NamedPoint


@dataclass(frozen=True)
class PassengerCluster:
    passenger_indices: list[int]
    station_lat: float
    station_lng: float
    station_passenger_index: int


def _init_centers(coords: np.ndarray, k: int, rng: np.random.Generator) -> np.ndarray:
    """k-means++ سبک برای مراکز اولیه."""
    n = coords.shape[0]
    k = min(k, n)
    centers = np.empty((k, coords.shape[1]), dtype=np.float64)
    first = int(rng.integers(0, n))
    centers[0] = coords[first]
    closest = ((coords - centers[0]) ** 2).sum(axis=1)
    for j in range(1, k):
        # احتمال متناسب با فاصلهٔ مربعی تا نزدیک‌ترین مرکز
        total = float(closest.sum())
        if total <= 0:
            centers[j] = coords[int(rng.integers(0, n))]
        else:
            probs = closest / total
            idx = int(rng.choice(n, p=probs))
            centers[j] = coords[idx]
        d2 = ((coords - centers[j]) ** 2).sum(axis=1)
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

    d2 = ((coords[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2)
    # regret: فاصلهٔ دوم − اول؛ اولویت با نقاطی که انتخاب محدودتری دارند
    part = np.partition(d2, 1, axis=1) if k > 1 else d2
    if k > 1:
        regret = part[:, 1] - part[:, 0]
    else:
        regret = np.zeros(n, dtype=np.float64)
    order = np.argsort(-regret)  # regret بزرگ‌تر اول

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
                # مرکز خالی را به نقطه‌ای دور از بقیه منتقل کن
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

    # از کل ناوگان استفاده کن تا پراکندگی چندشهری بهتر پوشش داده شود
    k_min = max(1, math.ceil(n / capacity))
    k = min(n_buses, n)

    coords = np.array([[p.lat, p.lng] for p in passengers], dtype=np.float64)
    rng = np.random.default_rng(seed)

    groups = _capacitated_kmeans(coords, k, capacity, rng)
    if groups is None and k > k_min:
        groups = _capacitated_kmeans(
            coords, k_min, capacity, np.random.default_rng(seed + 1)
        )
    if groups is None:
        return None

    if len(groups) > n_buses:
        return None
    if any(len(g) > capacity for g in groups):
        return None

    clusters: list[PassengerCluster] = []
    for g in groups:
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
