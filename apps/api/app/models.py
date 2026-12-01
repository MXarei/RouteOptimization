"""Pydantic request/response models."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class LatLng(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)


class NamedPoint(LatLng):
    id: str = Field(..., min_length=1)


class OptimizeRequest(BaseModel):
    drivers: list[NamedPoint]
    passengers: list[NamedPoint]
    destination: LatLng

    @field_validator("drivers")
    @classmethod
    def non_empty_drivers(cls, v: list[NamedPoint]) -> list[NamedPoint]:
        if not v:
            raise ValueError("at least one driver is required")
        ids = [d.id for d in v]
        if len(ids) != len(set(ids)):
            raise ValueError("driver ids must be unique")
        return v

    @field_validator("passengers")
    @classmethod
    def unique_passengers(cls, v: list[NamedPoint]) -> list[NamedPoint]:
        if not v:
            raise ValueError("at least one passenger is required")
        ids = [p.id for p in v]
        if len(ids) != len(set(ids)):
            raise ValueError("passenger ids must be unique")
        return v

    @model_validator(mode="after")
    def passengers_within_capacity(self) -> OptimizeRequest:
        """Capacity is at most 3 per driver; fewer passengers is allowed."""
        n_d = len(self.drivers)
        n_p = len(self.passengers)
        max_p = 3 * n_d
        if n_p > max_p:
            raise ValueError(
                f"|P|={n_p} exceeds capacity 3×|D|={max_p}; "
                f"add more drivers or remove {n_p - max_p} passenger(s)"
            )
        return self


class RouteStop(BaseModel):
    kind: Literal["driver", "passenger", "destination"]
    id: str | None = None
    lat: float
    lng: float


class DriverRoute(BaseModel):
    driver_id: str
    passenger_ids: list[str]
    stops: list[RouteStop]
    distance_m: float
    """Road-following polyline (lat/lng). Falls back to stop-to-stop if OSRM route fails."""
    path: list[LatLng] = Field(default_factory=list)
    path_is_road: bool = False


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


class OptimizeResponse(BaseModel):
    routes: list[DriverRoute]
    metrics: OptimizeMetrics
    status: Literal["ok", "infeasible"]
    message: str | None = None
