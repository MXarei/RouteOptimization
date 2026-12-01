"""Near assignment tests."""

from app.domain.near import (
    NEAR_K_LADDER,
    build_near_constraints,
    near_k_candidates,
    nearest_driver_ids,
)
from app.models import NamedPoint


def _drivers():
    # Spread along a line so nearest ranking is deterministic
    return [
        NamedPoint(id=f"d{i}", lat=35.0 + i * 0.01, lng=51.0)
        for i in range(8)
    ]


def test_nearest_driver_ids_order():
    drivers = _drivers()
    p = NamedPoint(id="p1", lat=35.025, lng=51.0)  # nearest d2,d3,d1,...
    ids = nearest_driver_ids(p, drivers, k=3)
    assert ids[0] == "d2"
    assert len(ids) == 3


def test_build_near_constraints_caps_at_n_drivers():
    drivers = _drivers()[:3]
    passengers = [NamedPoint(id="p1", lat=35.0, lng=51.0)]
    near = build_near_constraints(drivers, passengers, k=25)
    assert near.k_used == 3
    assert near.allowed["p1"] == frozenset({"d0", "d1", "d2"})


def test_near_k_ladder_ends_with_all():
    cands = near_k_candidates(12)
    assert cands[0] == NEAR_K_LADDER[0]
    assert cands[-1] == 12


def test_near_k_candidates_small_fleet():
    assert near_k_candidates(4) == [4]
