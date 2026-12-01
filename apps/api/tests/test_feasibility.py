"""Capacity-aware matching feasibility tests."""

from app.domain.feasibility import matching_feasible
from app.domain.near import NearConstraints


def test_feasible_simple():
    near = NearConstraints(
        allowed={
            "p1": frozenset({"d1"}),
            "p2": frozenset({"d1"}),
            "p3": frozenset({"d1"}),
        },
        k_used=1,
    )
    assert matching_feasible(near, capacity=3) is True


def test_infeasible_over_capacity_on_one_driver():
    near = NearConstraints(
        allowed={
            "p1": frozenset({"d1"}),
            "p2": frozenset({"d1"}),
            "p3": frozenset({"d1"}),
            "p4": frozenset({"d1"}),
        },
        k_used=1,
    )
    assert matching_feasible(near, capacity=3) is False


def test_feasible_two_drivers_partition():
    near = NearConstraints(
        allowed={
            "p1": frozenset({"d1", "d2"}),
            "p2": frozenset({"d1"}),
            "p3": frozenset({"d1"}),
            "p4": frozenset({"d2"}),
            "p5": frozenset({"d2"}),
            "p6": frozenset({"d2", "d1"}),
        },
        k_used=2,
    )
    assert matching_feasible(near, capacity=3) is True


def test_infeasible_hall_violation():
    # Four passengers can only go to two driver slots (capacity 3 each → 6,
    # but only d1 available for all four exclusive — wait, capacity 3 and 4 pax
    # only allowed on d1 → infeasible)
    near = NearConstraints(
        allowed={
            "p1": frozenset({"d1"}),
            "p2": frozenset({"d1"}),
            "p3": frozenset({"d1"}),
            "p4": frozenset({"d1"}),
            "p5": frozenset({"d2"}),
            "p6": frozenset({"d2"}),
        },
        k_used=1,
    )
    assert matching_feasible(near, capacity=3) is False
