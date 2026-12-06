"""Bus plan request/station contract."""

from app.models import (
    BUS_EMPTY_STATION_KEEP_M,
    BUS_MAX_STATIONS,
    BUS_NEW_STATION_MIN_M,
    BusOptimizeRequest,
    BusStation,
    LatLng,
    NamedPoint,
)


def test_bus_plan_constants():
    assert BUS_MAX_STATIONS == 5
    assert BUS_NEW_STATION_MIN_M == 700.0
    assert BUS_EMPTY_STATION_KEEP_M == 600.0


def test_optimize_request_defaults_unlocked_empty_plan():
    req = BusOptimizeRequest(
        buses=[NamedPoint(id="b1", lat=32.65, lng=51.67)],
        passengers=[NamedPoint(id="p1", lat=32.66, lng=51.68)],
        destination=LatLng(lat=33.05, lng=51.50),
    )
    assert req.reset_stations is False
    assert req.stations == []


def test_optimize_request_accepts_locked_stations():
    st = BusStation(
        id="s1",
        lat=32.7023,
        lng=51.6491,
        passenger_ids=["p1"],
        bus_id="b1",
        on_arterial=True,
        landmark_kind="four_way",
    )
    req = BusOptimizeRequest(
        buses=[NamedPoint(id="b1", lat=32.65, lng=51.67)],
        passengers=[NamedPoint(id="p1", lat=32.66, lng=51.68)],
        destination=LatLng(lat=33.05, lng=51.50),
        stations=[st],
        reset_stations=False,
    )
    assert req.stations[0].landmark_kind == "four_way"
    assert req.stations[0].on_arterial is True
