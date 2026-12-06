### Task 1: Contract — constants, station fields, request lock flags

**Files:**
- Modify: `apps/api/app/models.py`
- Modify: `apps/api/app/domain/bus_stations.py` (only if `BUS_MAX_STATIONS` import already exists — it does)
- Test: Create `apps/api/tests/test_bus_models.py`

**Interfaces:**
- Consumes: existing `BusOptimizeRequest`, `BusStation`
- Produces:
  - `BUS_MAX_STATIONS: int = 5`
  - `BUS_NEW_STATION_MIN_M: float = 700.0`
  - `BUS_EMPTY_STATION_KEEP_M: float = 600.0`
  - `BUS_LANDMARK_NEAR_M: float = 400.0`
  - `LandmarkKind = Literal["roundabout", "four_way", "traffic_signal", "named_place", "arterial", "none"]`
  - `BusStation.on_arterial: bool = False`
  - `BusStation.landmark_kind: LandmarkKind = "none"`
  - `BusOptimizeRequest.reset_stations: bool = False`
  - `BusOptimizeRequest.stations: list[BusStation] = Field(default_factory=list)`
  - `BusOptimizeMetrics.stations_locked: bool = False`

- [ ] **Step 1: Write the failing test**

Create `apps/api/tests/test_bus_models.py`:

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bat
cd /d E:\Projects\Driver\apps\api
.venv\Scripts\python.exe -m pytest tests\test_bus_models.py -v
```

Expected: FAIL (`BUS_MAX_STATIONS` / `reset_stations` missing). `bus_stations.py` already imports `BUS_MAX_STATIONS` from `models` — defining it here also unblocks that module.

- [ ] **Step 3: Write minimal implementation**

In `apps/api/app/models.py` next to `BUS_CAPACITY`:

```python
BUS_CAPACITY = 44
BUS_MAX_STATIONS = 5
BUS_NEW_STATION_MIN_M = 700.0
BUS_EMPTY_STATION_KEEP_M = 600.0
BUS_LANDMARK_NEAR_M = 400.0
BUS_WEIGHT_ACCESS = 2.0
BUS_WEIGHT_BUS = 1.0

LandmarkKind = Literal[
    "roundabout",
    "four_way",
    "traffic_signal",
    "named_place",
    "arterial",
    "none",
]
```

Update `BusOptimizeRequest` — **keep existing validators**; add:

```python
    stations: list[BusStation] = Field(default_factory=list)
    reset_stations: bool = False
```

Pydantic forward-ref: `BusStation` is defined **after** `BusOptimizeRequest` today. **Move `BusStation` (with new fields) above `BusOptimizeRequest`.**

```python
class BusStation(BaseModel):
    id: str
    lat: float
    lng: float
    passenger_ids: list[str]
    bus_id: str | None = None
    on_arterial: bool = False
    landmark_kind: LandmarkKind = "none"
```

Add on `BusOptimizeMetrics`:

```python
stations_snapped: bool = False
stations_locked: bool = False
```

- [ ] **Step 4: Run the tests and make sure they pass**

```bat
.venv\Scripts\python.exe -m pytest tests\test_bus_models.py tests\test_bus_optimize.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit** only the two files named below (do not stage unrelated dirty files):

```bat
git add apps/api/app/models.py apps/api/tests/test_bus_models.py
git commit -m "feat(bus): add locked-plan request fields and station landmark metadata"
```
