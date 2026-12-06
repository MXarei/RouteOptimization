"""Landmark snap: main street + junction preference; no alley/motorway."""

from app.services.arterial import snap_to_landmark_geometry


def _sec_ew():
    return {
        "highway": "secondary",
        "coords": [(32.7022, 51.6400), (32.7022, 51.6500), (32.7022, 51.6600)],
    }


def _res_alley():
    return {
        "highway": "residential",
        "coords": [(32.7010, 51.6490), (32.7030, 51.6490)],
    }


def test_prefers_four_way_on_secondary_over_residential_nearest():
    pt = snap_to_landmark_geometry(
        32.7015,
        51.6490,
        ways=[_res_alley(), _sec_ew()],
        landmarks=[{"kind": "four_way", "lat": 32.7022, "lng": 51.6491}],
        radius_m=1500,
        landmark_near_m=400,
    )
    assert pt is not None
    loc, kind, hw = pt
    assert kind == "four_way"
    assert hw == "secondary"
    assert abs(loc.lat - 32.7022) < 1e-4
    assert abs(loc.lng - 51.6491) < 1e-3


def test_rejects_residential_and_motorway_without_allowed_way():
    motor = {
        "highway": "motorway",
        "coords": [(32.70, 51.64), (32.70, 51.66)],
    }
    assert (
        snap_to_landmark_geometry(
            32.701,
            51.65,
            ways=[_res_alley(), motor],
            landmarks=[],
            radius_m=1500,
        )
        is None
    )


def test_trunk_rejected_without_landmark():
    trunk = {
        "highway": "trunk",
        "coords": [(32.7022, 51.64), (32.7022, 51.66)],
    }
    assert (
        snap_to_landmark_geometry(
            32.7023,
            51.65,
            ways=[trunk],
            landmarks=[],
            radius_m=1500,
            landmark_near_m=400,
        )
        is None
    )


def test_trunk_ok_with_roundabout():
    trunk = {
        "highway": "trunk",
        "coords": [(32.7022, 51.64), (32.7022, 51.66)],
    }
    pt = snap_to_landmark_geometry(
        32.7023,
        51.65,
        ways=[trunk],
        landmarks=[{"kind": "roundabout", "lat": 32.7022, "lng": 51.6500}],
        radius_m=1500,
        landmark_near_m=400,
    )
    assert pt is not None
    assert pt[1] == "roundabout"
    assert pt[2] == "trunk"


def test_midblock_arterial_when_no_landmark():
    pt = snap_to_landmark_geometry(
        32.7025,
        51.6500,
        ways=[_sec_ew()],
        landmarks=[],
        radius_m=1500,
        landmark_near_m=400,
    )
    assert pt is not None
    assert pt[1] == "arterial"
    assert pt[2] == "secondary"
