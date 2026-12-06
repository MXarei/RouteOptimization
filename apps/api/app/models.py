"""Pydantic request/response models."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class LatLng(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)


DepartHour = Literal[16, 18]
TripDirection = Literal["to_work", "to_home"]
TripLegs = Literal["to_work", "to_home", "both"]


class NamedPoint(LatLng):
    id: str = Field(..., min_length=1)
    """نام نمایشی (جستجو / UI)"""
    name: str | None = None
    """رفت / برگشت / هر دو — دادهٔ قدیمی بدون مقدار = both"""
    trip_legs: TripLegs | None = "both"
    """ساعت حرکت برگشت (۱۶ یا ۱۸)؛ اگر فقط رفت باشد لازم نیست."""
    depart_hour: DepartHour | None = None


def participates_in(point: NamedPoint, direction: TripDirection) -> bool:
    legs = point.trip_legs or "both"
    return legs == "both" or legs == direction


def filter_for_direction(
    points: list[NamedPoint], direction: TripDirection
) -> list[NamedPoint]:
    return [p for p in points if participates_in(p, direction)]


QualityMode = Literal["fast", "balanced", "precise", "ultra"]


class OptimizeRequest(BaseModel):
    drivers: list[NamedPoint]
    passengers: list[NamedPoint]
    destination: LatLng
    quality: QualityMode = Field(
        default="balanced",
        description=(
            "fast≈سریع، balanced≈متعادل، precise≈دقیق، "
            "ultra≈بهترین ممکن (زمان خیلی طولانی، بدون Near تنگ)"
        ),
    )
    """to_work: خانه‌ها→مورچه‌خورت | to_home: مورچه‌خورت→خانه‌ها با ساعت ۱۶/۱۸"""
    direction: TripDirection = "to_work"

    @field_validator("drivers")
    @classmethod
    def non_empty_drivers(cls, v: list[NamedPoint]) -> list[NamedPoint]:
        if not v:
            raise ValueError("at least one driver is required")
        ids = [d.id for d in v]
        if len(ids) != len(set(ids)):
            seen: set[str] = set()
            dups: list[str] = []
            for i in ids:
                if i in seen and i not in dups:
                    dups.append(i)
                seen.add(i)
            raise ValueError(
                "driver ids must be unique; duplicates: " + ", ".join(dups[:12])
            )
        return v

    @field_validator("passengers")
    @classmethod
    def unique_passengers(cls, v: list[NamedPoint]) -> list[NamedPoint]:
        if not v:
            raise ValueError("at least one passenger is required")
        ids = [p.id for p in v]
        if len(ids) != len(set(ids)):
            seen: set[str] = set()
            dups: list[str] = []
            for i in ids:
                if i in seen and i not in dups:
                    dups.append(i)
                seen.add(i)
            raise ValueError(
                "passenger ids must be unique; duplicates: "
                + ", ".join(dups[:12])
            )
        return v

    @model_validator(mode="after")
    def passengers_within_capacity(self) -> OptimizeRequest:
        """Capacity is at most 3 per driver among those active for this direction."""
        drivers = filter_for_direction(self.drivers, self.direction)
        passengers = filter_for_direction(self.passengers, self.direction)
        n_d = len(drivers)
        n_p = len(passengers)
        if n_d == 0:
            raise ValueError(
                f"no drivers with trip_legs covering {self.direction}"
            )
        if n_p == 0:
            raise ValueError(
                f"no passengers with trip_legs covering {self.direction}"
            )
        max_p = 3 * n_d
        if self.direction == "to_home":
            missing_p = [
                p.id for p in passengers if p.depart_hour not in (16, 18)
            ]
            if missing_p:
                raise ValueError(
                    "to_home requires depart_hour 16 or 18 for every active "
                    f"passenger; missing/invalid: {missing_p[:8]}"
                )
            missing_d = [
                d.id for d in drivers if d.depart_hour not in (16, 18)
            ]
            if missing_d:
                raise ValueError(
                    "to_home requires depart_hour 16 or 18 for every active "
                    f"driver; missing/invalid: {missing_d[:8]}"
                )
            for hour in (16, 18):
                n_p_h = sum(1 for p in passengers if p.depart_hour == hour)
                n_d_h = sum(1 for d in drivers if d.depart_hour == hour)
                if n_p_h == 0:
                    continue
                if n_d_h == 0:
                    raise ValueError(
                        f"hour {hour}: {n_p_h} passenger(s) but no drivers "
                        f"with depart_hour={hour}"
                    )
                cap_h = 3 * n_d_h
                if n_p_h > cap_h:
                    raise ValueError(
                        f"hour {hour}: |P|={n_p_h} exceeds capacity "
                        f"3×|D_hour|={cap_h}"
                    )
            return self
        if n_p > max_p:
            raise ValueError(
                f"|P|={n_p} exceeds capacity 3×|D|={max_p}; "
                f"add more drivers or remove {n_p - max_p} passenger(s)"
            )
        return self


class RouteStop(BaseModel):
    kind: Literal["driver", "passenger", "destination", "station"]
    id: str | None = None
    lat: float
    lng: float


BUS_CAPACITY = 44
BUS_MAX_STATIONS = 5
BUS_NEW_STATION_MIN_M = 700.0
BUS_EMPTY_STATION_KEEP_M = 600.0
BUS_LANDMARK_NEAR_M = 400.0
# تعادل دقت: دسترسی مسافر مهم‌تر از حرکت اتوبوس (وزن ۲:۱)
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


class BusStation(BaseModel):
    id: str
    lat: float
    lng: float
    passenger_ids: list[str]
    bus_id: str | None = None
    on_arterial: bool = False
    landmark_kind: LandmarkKind = "none"


class BusOptimizeRequest(BaseModel):
    """اتوبوس‌ها + مسافران اتوبوس (جدا از تاکسی). ظرفیت هر اتوبوس = ۴۴، یک ایستگاه."""

    buses: list[NamedPoint]
    passengers: list[NamedPoint]
    destination: LatLng
    stations: list[BusStation] = Field(default_factory=list)
    reset_stations: bool = False

    @field_validator("buses")
    @classmethod
    def non_empty_buses(cls, v: list[NamedPoint]) -> list[NamedPoint]:
        if not v:
            raise ValueError("at least one bus is required")
        ids = [b.id for b in v]
        if len(ids) != len(set(ids)):
            raise ValueError("bus ids must be unique")
        return v

    @field_validator("passengers")
    @classmethod
    def unique_bus_passengers(cls, v: list[NamedPoint]) -> list[NamedPoint]:
        if not v:
            raise ValueError("at least one passenger is required")
        ids = [p.id for p in v]
        if len(ids) != len(set(ids)):
            raise ValueError("passenger ids must be unique")
        return v

    @model_validator(mode="after")
    def within_bus_fleet_capacity(self) -> BusOptimizeRequest:
        n_b = len(self.buses)
        n_p = len(self.passengers)
        max_p = BUS_CAPACITY * n_b
        if n_p > max_p:
            need = (n_p + BUS_CAPACITY - 1) // BUS_CAPACITY
            raise ValueError(
                f"|P|={n_p} exceeds capacity {BUS_CAPACITY}×|B|={max_p}; "
                f"need at least {need} bus(es)"
            )
        return self


class BusOptimizeMetrics(BaseModel):
    total_distance_m: float
    mean_distance_m: float
    max_distance_m: float
    station_count: int
    buses_used: int
    solve_time_sec: float
    full_coverage: bool
    capacity: int = BUS_CAPACITY
    distance_source: Literal["osrm", "arterial", "approximate"]
    approximate: bool
    road_geometry: bool = False
    """True وقتی همهٔ ایستگاه‌ها روی خیابان شریانی یا، در نبود آن، شبکهٔ جاده snap شده‌اند."""
    stations_snapped: bool = False
    stations_locked: bool = False


class BusOptimizeResponse(BaseModel):
    routes: list[DriverRoute]
    stations: list[BusStation]
    metrics: BusOptimizeMetrics
    status: Literal["ok", "infeasible"]
    message: str | None = None


class DriverRoute(BaseModel):
    driver_id: str
    passenger_ids: list[str]
    stops: list[RouteStop]
    distance_m: float
    """Road-following polyline (lat/lng). Falls back to stop-to-stop if OSRM route fails."""
    path: list[LatLng] = Field(default_factory=list)
    path_is_road: bool = False
    """ساعت حرکت مسیر برگشت (۱۶ یا ۱۸)"""
    depart_hour: DepartHour | None = None


class OptimizeMetrics(BaseModel):
    total_distance_m: float
    mean_distance_m: float
    max_distance_m: float
    near_k_used: int
    solve_time_sec: float
    full_coverage: bool
    exactly_3_per_driver: bool
    distance_source: Literal["osrm", "approximate"]
    approximate: bool
    road_geometry: bool = False
    direction: TripDirection = "to_work"


class OptimizeResponse(BaseModel):
    routes: list[DriverRoute]
    metrics: OptimizeMetrics
    status: Literal["ok", "infeasible"]
    message: str | None = None


class RouteGeometryRequest(BaseModel):
    stops: list[LatLng]


class RouteGeometryResponse(BaseModel):
    path: list[LatLng]
    path_is_road: bool


class ScenarioState(BaseModel):
    """Persisted drivers / passengers / destination (and optional last solve)."""

    drivers: list[NamedPoint] = Field(default_factory=list)
    passengers: list[NamedPoint] = Field(default_factory=list)
    destination: LatLng | None = None
    routes: list[DriverRoute] = Field(default_factory=list)
    metrics: OptimizeMetrics | None = None
    direction: TripDirection = "to_work"


class BusScenarioState(BaseModel):
    """سناریوی اتوبوس — جدا از تاکسی؛ در DB با عنوان «اتوبوس» ذخیره می‌شود."""

    buses: list[NamedPoint] = Field(default_factory=list)
    passengers: list[NamedPoint] = Field(default_factory=list)
    destination: LatLng | None = None
    routes: list[DriverRoute] = Field(default_factory=list)
    stations: list[BusStation] = Field(default_factory=list)
    metrics: BusOptimizeMetrics | None = None
