"""SQLAlchemy models mapped to schema RouteOptimization."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKeyConstraint,
    Integer,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.db import get_schema

SCHEMA = get_schema()


class Base(DeclarativeBase):
    pass


class ScenarioRow(Base):
    __tablename__ = "scenarios"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(Text, nullable=False, default="default")
    destination_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    destination_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    """to_work | to_home"""
    direction: Mapped[str] = mapped_column(Text, nullable=False, default="to_work")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    drivers: Mapped[list[DriverRow]] = relationship(
        back_populates="scenario", cascade="all, delete-orphan"
    )
    passengers: Mapped[list[PassengerRow]] = relationship(
        back_populates="scenario", cascade="all, delete-orphan"
    )
    routes: Mapped[list[RouteRow]] = relationship(
        back_populates="scenario", cascade="all, delete-orphan"
    )
    metrics: Mapped[MetricsRow | None] = relationship(
        back_populates="scenario", uselist=False, cascade="all, delete-orphan"
    )


class DriverRow(Base):
    __tablename__ = "drivers"
    __table_args__ = (
        ForeignKeyConstraint(
            ["scenario_id"], [f"{SCHEMA}.scenarios.id"], ondelete="CASCADE"
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    scenario_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True
    )
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    name: Mapped[str | None] = mapped_column(Text, nullable=True)
    """to_work | to_home | both"""
    trip_legs: Mapped[str] = mapped_column(Text, nullable=False, default="both")
    """ساعت حرکت برگشت: ۱۶ یا ۱۸ (مسیر رفت NULL)"""
    depart_hour: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    scenario: Mapped[ScenarioRow] = relationship(back_populates="drivers")


class PassengerRow(Base):
    __tablename__ = "passengers"
    __table_args__ = (
        ForeignKeyConstraint(
            ["scenario_id"], [f"{SCHEMA}.scenarios.id"], ondelete="CASCADE"
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    scenario_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True
    )
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    name: Mapped[str | None] = mapped_column(Text, nullable=True)
    """to_work | to_home | both"""
    trip_legs: Mapped[str] = mapped_column(Text, nullable=False, default="both")
    """ساعت حرکت برگشت: ۱۶ یا ۱۸ (مسیر رفت NULL)"""
    depart_hour: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    scenario: Mapped[ScenarioRow] = relationship(back_populates="passengers")


class RouteRow(Base):
    __tablename__ = "routes"
    __table_args__ = (
        # یک راننده می‌تواند دو مسیر برگشت (۱۶ و ۱۸) داشته باشد
        UniqueConstraint(
            "scenario_id", "driver_id", "depart_hour", name="uq_routes_driver_hour"
        ),
        ForeignKeyConstraint(
            ["scenario_id"], [f"{SCHEMA}.scenarios.id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["scenario_id", "driver_id"],
            [f"{SCHEMA}.drivers.scenario_id", f"{SCHEMA}.drivers.id"],
            ondelete="CASCADE",
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    scenario_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    driver_id: Mapped[str] = mapped_column(Text, nullable=False)
    passenger_ids: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    distance_m: Mapped[float] = mapped_column(Float, default=0.0)
    stops_json: Mapped[dict | list] = mapped_column(JSONB, default=list)
    path_json: Mapped[dict | list] = mapped_column(JSONB, default=list)
    path_is_road: Mapped[bool] = mapped_column(Boolean, default=False)
    """ساعت حرکت مسیر برگشت؛ برای رفت NULL (در یکتایی به‌صورت ۰ ذخیره می‌شود)"""
    depart_hour: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    scenario: Mapped[ScenarioRow] = relationship(back_populates="routes")


class MetricsRow(Base):
    __tablename__ = "optimize_metrics"
    __table_args__ = (
        ForeignKeyConstraint(
            ["scenario_id"], [f"{SCHEMA}.scenarios.id"], ondelete="CASCADE"
        ),
        {"schema": SCHEMA},
    )

    scenario_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True
    )
    metrics_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    scenario: Mapped[ScenarioRow] = relationship(back_populates="metrics")
