"""Persist scenario to PostgreSQL; fall back to JSON file if DB is unreachable."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import delete, select, text
from sqlalchemy.orm import selectinload

from app.db import SessionLocal, get_schema
from app.db_models import (
    DriverRow,
    MetricsRow,
    PassengerRow,
    RouteRow,
    ScenarioRow,
)
from app.models import (
    BusOptimizeMetrics,
    BusScenarioState,
    BusStation,
    DriverRoute,
    LatLng,
    NamedPoint,
    OptimizeMetrics,
    RouteStop,
    ScenarioState,
)

logger = logging.getLogger(__name__)

DEFAULT_NAME = "default"  # سازگاری با دادهٔ قدیمی
BUS_SCENARIO_NAME = "اتوبوس"
DATA_DIR = Path(__file__).resolve().parents[2] / "data"
SCENARIO_PATH = DATA_DIR / "scenario.json"
BUS_SCENARIO_PATH = DATA_DIR / "scenario_bus.json"


def scenario_title(direction: str | None) -> str:
    """عنوان ذخیره‌سازی در DB: رفت | برگشت"""
    return "برگشت" if direction == "to_home" else "رفت"


def _scenario_file(direction: str | None) -> Path:
    key = "to_home" if direction == "to_home" else "to_work"
    return DATA_DIR / f"scenario_{key}.json"


async def ensure_schema() -> None:
    """افزودن ستون‌های direction / depart_hour و یکتایی مسیر برای نوبت ۱۶/۱۸."""
    schema = get_schema()

    async def _run(sql: str) -> None:
        async with SessionLocal() as session:
            await session.execute(text(f'SET search_path TO "{schema}", public'))
            await session.execute(text(sql))
            await session.commit()

    steps = [
        (
            f'ALTER TABLE "{schema}".scenarios '
            f"ADD COLUMN IF NOT EXISTS direction TEXT NOT NULL DEFAULT 'to_work'"
        ),
        (
            f'ALTER TABLE "{schema}".drivers '
            f"ADD COLUMN IF NOT EXISTS depart_hour INTEGER NULL"
        ),
        (
            f'ALTER TABLE "{schema}".drivers '
            f"ADD COLUMN IF NOT EXISTS name TEXT NULL"
        ),
        (
            f'ALTER TABLE "{schema}".drivers '
            f"ADD COLUMN IF NOT EXISTS trip_legs TEXT NOT NULL DEFAULT 'both'"
        ),
        (
            f'ALTER TABLE "{schema}".passengers '
            f"ADD COLUMN IF NOT EXISTS depart_hour INTEGER NULL"
        ),
        (
            f'ALTER TABLE "{schema}".passengers '
            f"ADD COLUMN IF NOT EXISTS name TEXT NULL"
        ),
        (
            f'ALTER TABLE "{schema}".passengers '
            f"ADD COLUMN IF NOT EXISTS trip_legs TEXT NOT NULL DEFAULT 'both'"
        ),
        (
            f'ALTER TABLE "{schema}".routes '
            f"ADD COLUMN IF NOT EXISTS depart_hour INTEGER NULL"
        ),
        (
            f'ALTER TABLE "{schema}".routes '
            f"DROP CONSTRAINT IF EXISTS routes_scenario_id_driver_id_key"
        ),
        (
            f'UPDATE "{schema}".routes SET depart_hour = 0 WHERE depart_hour IS NULL'
        ),
    ]
    try:
        for sql in steps:
            try:
                await _run(sql)
            except Exception as exc:  # noqa: BLE001
                logger.warning("schema migrate step skipped: %s (%s)", sql[:90], exc)
        # یکتایی جدید؛ اگر از قبل باشد نادیده بگیر
        try:
            await _run(
                f'ALTER TABLE "{schema}".routes '
                f"ADD CONSTRAINT uq_routes_driver_hour "
                f"UNIQUE (scenario_id, driver_id, depart_hour)"
            )
        except Exception as exc:  # noqa: BLE001
            logger.info("uq_routes_driver_hour already present or skipped: %s", exc)
        logger.info("DB schema ensure_schema done for %s", schema)
    except Exception as exc:  # noqa: BLE001
        logger.warning("ensure_schema failed (non-fatal): %s", exc)


def _ensure_data_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def _load_file(direction: str | None = None) -> ScenarioState | None:
    _ensure_data_dir()
    path = _scenario_file(direction)
    candidates = [path]
    if direction != "to_home":
        candidates.append(SCENARIO_PATH)  # فایل قدیمی بدون پسوند
    for p in candidates:
        if not p.exists():
            continue
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            return ScenarioState.model_validate(raw)
        except Exception as exc:  # noqa: BLE001
            logger.warning("JSON load failed (%s): %s", p.name, exc)
    return None


def _slim_routes(state: ScenarioState) -> ScenarioState:
    """Drop heavy OSRM polylines so JSON/DB stay small and save reliably."""
    slim_routes: list[DriverRoute] = []
    for r in state.routes:
        stop_path = [LatLng(lat=s.lat, lng=s.lng) for s in r.stops]
        slim_routes.append(
            DriverRoute(
                driver_id=r.driver_id,
                passenger_ids=list(r.passenger_ids),
                stops=list(r.stops),
                distance_m=r.distance_m,
                path=stop_path,
                path_is_road=False,
                depart_hour=r.depart_hour,
            )
        )
    metrics = state.metrics
    if metrics is not None:
        metrics = metrics.model_copy(update={"road_geometry": False})
    return ScenarioState(
        drivers=state.drivers,
        passengers=state.passengers,
        destination=state.destination,
        routes=slim_routes,
        metrics=metrics,
        direction=state.direction,
    )


def _save_file(state: ScenarioState) -> ScenarioState:
    _ensure_data_dir()
    slim = _slim_routes(state)
    path = _scenario_file(slim.direction)
    path.write_text(slim.model_dump_json(indent=2), encoding="utf-8")
    return slim


def _clear_file(direction: str | None = None) -> None:
    _ensure_data_dir()
    path = _scenario_file(direction)
    if path.exists():
        path.unlink()
    if direction != "to_home" and SCENARIO_PATH.exists():
        SCENARIO_PATH.unlink()


def _to_state(row: ScenarioRow) -> ScenarioState:
    dest = None
    if row.destination_lat is not None and row.destination_lng is not None:
        dest = LatLng(lat=row.destination_lat, lng=row.destination_lng)

    def _legs(raw: str | None) -> str:
        return raw if raw in ("to_work", "to_home", "both") else "both"

    drivers = [
        NamedPoint(
            id=d.id,
            lat=d.lat,
            lng=d.lng,
            name=getattr(d, "name", None) or None,
            trip_legs=_legs(getattr(d, "trip_legs", None)),  # type: ignore[arg-type]
            depart_hour=d.depart_hour if d.depart_hour in (16, 18) else None,
        )
        for d in sorted(row.drivers, key=lambda x: x.id)
    ]
    passengers = [
        NamedPoint(
            id=p.id,
            lat=p.lat,
            lng=p.lng,
            name=getattr(p, "name", None) or None,
            trip_legs=_legs(getattr(p, "trip_legs", None)),  # type: ignore[arg-type]
            depart_hour=p.depart_hour if p.depart_hour in (16, 18) else None,
        )
        for p in sorted(row.passengers, key=lambda x: x.id)
    ]

    routes: list[DriverRoute] = []
    for r in sorted(
        row.routes,
        key=lambda x: (x.driver_id, x.depart_hour or 0),
    ):
        stops = [RouteStop.model_validate(s) for s in (r.stops_json or [])]
        path = [LatLng.model_validate(p) for p in (r.path_json or [])]
        hour = r.depart_hour if r.depart_hour in (16, 18) else None
        routes.append(
            DriverRoute(
                driver_id=r.driver_id,
                passenger_ids=list(r.passenger_ids or []),
                stops=stops,
                distance_m=float(r.distance_m or 0),
                path=path,
                path_is_road=bool(r.path_is_road),
                depart_hour=hour,  # type: ignore[arg-type]
            )
        )

    metrics = None
    if row.metrics and row.metrics.metrics_json:
        try:
            metrics = OptimizeMetrics.model_validate(row.metrics.metrics_json)
        except Exception:  # noqa: BLE001
            metrics = None

    direction = getattr(row, "direction", None) or "to_work"
    if direction not in ("to_work", "to_home"):
        direction = "to_work"

    return ScenarioState(
        drivers=drivers,
        passengers=passengers,
        destination=dest,
        routes=routes,
        metrics=metrics,
        direction=direction,  # type: ignore[arg-type]
    )


async def _db_load(direction: str | None = None) -> ScenarioState | None:
    schema = get_schema()
    title = scenario_title(direction)
    names = [title]
    # سازگاری: سناریوی قدیمی default را برای رفت بخوان
    if direction != "to_home":
        names.append(DEFAULT_NAME)

    async with SessionLocal() as session:
        await session.execute(text(f'SET search_path TO "{schema}", public'))
        row = None
        for name in names:
            result = await session.execute(
                select(ScenarioRow)
                .where(ScenarioRow.name == name)
                .options(
                    selectinload(ScenarioRow.drivers),
                    selectinload(ScenarioRow.passengers),
                    selectinload(ScenarioRow.routes),
                    selectinload(ScenarioRow.metrics),
                )
            )
            row = result.scalar_one_or_none()
            if row and (
                row.drivers
                or row.passengers
                or row.routes
                or row.destination_lat is not None
            ):
                break
            if row is None and name == title:
                continue
        if not row:
            return ScenarioState(direction="to_home" if direction == "to_home" else "to_work")  # type: ignore[arg-type]
        state = _to_state(row)
        # اگر از default خوانده شد، direction را با درخواست هم‌تراز کن
        if direction in ("to_work", "to_home"):
            state.direction = direction  # type: ignore[assignment]
        return state


async def _db_save(state: ScenarioState) -> ScenarioState:
    schema = get_schema()
    title = scenario_title(state.direction)
    async with SessionLocal() as session:
        await session.execute(text(f'SET search_path TO "{schema}", public'))
        result = await session.execute(
            select(ScenarioRow).where(ScenarioRow.name == title)
        )
        row = result.scalar_one_or_none()
        if not row:
            row = ScenarioRow(name=title)
            session.add(row)
            await session.flush()

        await session.execute(delete(RouteRow).where(RouteRow.scenario_id == row.id))
        await session.execute(
            delete(MetricsRow).where(MetricsRow.scenario_id == row.id)
        )
        await session.execute(
            delete(PassengerRow).where(PassengerRow.scenario_id == row.id)
        )
        await session.execute(
            delete(DriverRow).where(DriverRow.scenario_id == row.id)
        )

        if state.destination:
            row.destination_lat = state.destination.lat
            row.destination_lng = state.destination.lng
        else:
            row.destination_lat = None
            row.destination_lng = None
        row.name = title
        row.direction = state.direction or "to_work"
        row.updated_at = datetime.now(timezone.utc)

        for d in state.drivers:
            session.add(
                DriverRow(
                    id=d.id,
                    scenario_id=row.id,
                    lat=d.lat,
                    lng=d.lng,
                    name=(d.name or None),
                    trip_legs=d.trip_legs or "both",
                    depart_hour=d.depart_hour,
                )
            )
        await session.flush()

        for p in state.passengers:
            session.add(
                PassengerRow(
                    id=p.id,
                    scenario_id=row.id,
                    lat=p.lat,
                    lng=p.lng,
                    name=(p.name or None),
                    trip_legs=p.trip_legs or "both",
                    depart_hour=p.depart_hour,
                )
            )

        for r in state.routes:
            # فقط توقف‌ها را نگه می‌داریم؛ polyline جاده از OSRM دوباره ساخته می‌شود
            stop_path = [{"lat": s.lat, "lng": s.lng} for s in r.stops]
            # یکتایی (scenario, driver, hour): برای رفت hour=0
            hour_key = r.depart_hour if r.depart_hour in (16, 18) else 0
            session.add(
                RouteRow(
                    scenario_id=row.id,
                    driver_id=r.driver_id,
                    passenger_ids=list(r.passenger_ids),
                    distance_m=r.distance_m,
                    stops_json=[s.model_dump() for s in r.stops],
                    path_json=stop_path,
                    path_is_road=False,
                    depart_hour=hour_key,
                )
            )

        if state.metrics:
            session.add(
                MetricsRow(
                    scenario_id=row.id,
                    metrics_json=state.metrics.model_dump(),
                )
            )

        await session.commit()
        return state


async def _db_clear(direction: str | None = None) -> None:
    schema = get_schema()
    title = scenario_title(direction)
    names = [title]
    if direction != "to_home":
        names.append(DEFAULT_NAME)
    async with SessionLocal() as session:
        await session.execute(text(f'SET search_path TO "{schema}", public'))
        for name in names:
            result = await session.execute(
                select(ScenarioRow).where(ScenarioRow.name == name)
            )
            row = result.scalar_one_or_none()
            if not row:
                continue
            await session.execute(delete(RouteRow).where(RouteRow.scenario_id == row.id))
            await session.execute(
                delete(MetricsRow).where(MetricsRow.scenario_id == row.id)
            )
            await session.execute(
                delete(PassengerRow).where(PassengerRow.scenario_id == row.id)
            )
            await session.execute(
                delete(DriverRow).where(DriverRow.scenario_id == row.id)
            )
            row.destination_lat = None
            row.destination_lng = None
            row.updated_at = datetime.now(timezone.utc)
        await session.commit()


def _state_has_data(state: ScenarioState | None) -> bool:
    if state is None:
        return False
    return bool(
        state.drivers
        or state.passengers
        or state.routes
        or state.destination is not None
    )


async def load_scenario(direction: str | None = None) -> ScenarioState | None:
    """
    فقط بخوان؛ چیزی در DB ننویس.
    سناریو با عنوان رفت/برگشت بر اساس direction.
    """
    try:
        db_state = await _db_load(direction)
        if _state_has_data(db_state):
            return db_state
        return db_state
    except Exception as exc:  # noqa: BLE001
        logger.warning("DB unreachable for load (%s); using JSON fallback", exc)
        return _load_file(direction)


async def save_scenario(state: ScenarioState) -> ScenarioState:
    slim = _slim_routes(state)
    title = scenario_title(slim.direction)
    _save_file(slim)
    try:
        saved = await _db_save(slim)
        logger.info(
            "Saved scenario «%s» to DB (%s drivers, %s passengers, %s routes)",
            title,
            len(slim.drivers),
            len(slim.passengers),
            len(slim.routes),
        )
        return saved
    except Exception as exc:  # noqa: BLE001
        logger.warning("DB unreachable for save (%s); kept JSON fallback", exc)
        return slim


async def clear_scenario(direction: str | None = None) -> None:
    _clear_file(direction)
    try:
        await _db_clear(direction)
    except Exception as exc:  # noqa: BLE001
        logger.warning("DB unreachable for clear (%s); cleared JSON only", exc)


# ---------------------------------------------------------------------------
# Bus scenario (جدا از تاکسی؛ عنوان ثابت «اتوبوس»)
# ---------------------------------------------------------------------------


def _slim_bus_routes(state: BusScenarioState) -> BusScenarioState:
    slim_routes: list[DriverRoute] = []
    for r in state.routes:
        stop_path = [LatLng(lat=s.lat, lng=s.lng) for s in r.stops]
        slim_routes.append(
            DriverRoute(
                driver_id=r.driver_id,
                passenger_ids=list(r.passenger_ids),
                stops=list(r.stops),
                distance_m=r.distance_m,
                path=stop_path,
                path_is_road=False,
                depart_hour=r.depart_hour,
            )
        )
    metrics = state.metrics
    if metrics is not None:
        metrics = metrics.model_copy(update={"road_geometry": False})
    return BusScenarioState(
        buses=state.buses,
        passengers=state.passengers,
        destination=state.destination,
        routes=slim_routes,
        stations=list(state.stations),
        metrics=metrics,
    )


def _load_bus_file() -> BusScenarioState | None:
    _ensure_data_dir()
    if not BUS_SCENARIO_PATH.exists():
        return None
    try:
        raw = json.loads(BUS_SCENARIO_PATH.read_text(encoding="utf-8"))
        return BusScenarioState.model_validate(raw)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Bus JSON load failed: %s", exc)
        return None


def _save_bus_file(state: BusScenarioState) -> BusScenarioState:
    _ensure_data_dir()
    slim = _slim_bus_routes(state)
    BUS_SCENARIO_PATH.write_text(slim.model_dump_json(indent=2), encoding="utf-8")
    return slim


def _clear_bus_file() -> None:
    _ensure_data_dir()
    if BUS_SCENARIO_PATH.exists():
        BUS_SCENARIO_PATH.unlink()


def _bus_state_has_data(state: BusScenarioState | None) -> bool:
    if state is None:
        return False
    return bool(
        state.buses
        or state.passengers
        or state.routes
        or state.stations
        or state.destination is not None
    )


def _row_to_bus_state(row: ScenarioRow) -> BusScenarioState:
    dest = None
    if row.destination_lat is not None and row.destination_lng is not None:
        dest = LatLng(lat=row.destination_lat, lng=row.destination_lng)

    buses = [
        NamedPoint(
            id=d.id,
            lat=d.lat,
            lng=d.lng,
            name=getattr(d, "name", None) or None,
        )
        for d in sorted(row.drivers, key=lambda x: x.id)
    ]
    passengers = [
        NamedPoint(
            id=p.id,
            lat=p.lat,
            lng=p.lng,
            name=getattr(p, "name", None) or None,
        )
        for p in sorted(row.passengers, key=lambda x: x.id)
    ]

    routes: list[DriverRoute] = []
    for r in sorted(row.routes, key=lambda x: x.driver_id):
        stops = [RouteStop.model_validate(s) for s in (r.stops_json or [])]
        path = [LatLng.model_validate(p) for p in (r.path_json or [])]
        routes.append(
            DriverRoute(
                driver_id=r.driver_id,
                passenger_ids=list(r.passenger_ids or []),
                stops=stops,
                distance_m=float(r.distance_m or 0),
                path=path,
                path_is_road=bool(r.path_is_road),
            )
        )

    metrics: BusOptimizeMetrics | None = None
    stations: list[BusStation] = []
    if row.metrics and row.metrics.metrics_json:
        blob = row.metrics.metrics_json
        try:
            if isinstance(blob, dict) and "stations" in blob:
                stations = [
                    BusStation.model_validate(s) for s in (blob.get("stations") or [])
                ]
                metrics_raw = blob.get("metrics")
                if metrics_raw:
                    metrics = BusOptimizeMetrics.model_validate(metrics_raw)
            else:
                metrics = BusOptimizeMetrics.model_validate(blob)
        except Exception:  # noqa: BLE001
            metrics = None
            stations = []

    return BusScenarioState(
        buses=buses,
        passengers=passengers,
        destination=dest,
        routes=routes,
        stations=stations,
        metrics=metrics,
    )


async def _db_load_bus() -> BusScenarioState | None:
    schema = get_schema()
    async with SessionLocal() as session:
        await session.execute(text(f'SET search_path TO "{schema}", public'))
        result = await session.execute(
            select(ScenarioRow)
            .where(ScenarioRow.name == BUS_SCENARIO_NAME)
            .options(
                selectinload(ScenarioRow.drivers),
                selectinload(ScenarioRow.passengers),
                selectinload(ScenarioRow.routes),
                selectinload(ScenarioRow.metrics),
            )
        )
        row = result.scalar_one_or_none()
        if not row:
            return BusScenarioState()
        return _row_to_bus_state(row)


async def _db_save_bus(state: BusScenarioState) -> BusScenarioState:
    schema = get_schema()
    async with SessionLocal() as session:
        await session.execute(text(f'SET search_path TO "{schema}", public'))
        result = await session.execute(
            select(ScenarioRow).where(ScenarioRow.name == BUS_SCENARIO_NAME)
        )
        row = result.scalar_one_or_none()
        if not row:
            row = ScenarioRow(name=BUS_SCENARIO_NAME, direction="to_work")
            session.add(row)
            await session.flush()

        await session.execute(delete(RouteRow).where(RouteRow.scenario_id == row.id))
        await session.execute(
            delete(MetricsRow).where(MetricsRow.scenario_id == row.id)
        )
        await session.execute(
            delete(PassengerRow).where(PassengerRow.scenario_id == row.id)
        )
        await session.execute(
            delete(DriverRow).where(DriverRow.scenario_id == row.id)
        )

        if state.destination:
            row.destination_lat = state.destination.lat
            row.destination_lng = state.destination.lng
        else:
            row.destination_lat = None
            row.destination_lng = None
        row.name = BUS_SCENARIO_NAME
        row.direction = "to_work"
        row.updated_at = datetime.now(timezone.utc)

        for b in state.buses:
            session.add(
                DriverRow(
                    id=b.id,
                    scenario_id=row.id,
                    lat=b.lat,
                    lng=b.lng,
                    name=(b.name or None),
                    trip_legs="both",
                    depart_hour=None,
                )
            )
        await session.flush()

        for p in state.passengers:
            session.add(
                PassengerRow(
                    id=p.id,
                    scenario_id=row.id,
                    lat=p.lat,
                    lng=p.lng,
                    name=(p.name or None),
                    trip_legs="both",
                    depart_hour=None,
                )
            )

        for r in state.routes:
            stop_path = [{"lat": s.lat, "lng": s.lng} for s in r.stops]
            session.add(
                RouteRow(
                    scenario_id=row.id,
                    driver_id=r.driver_id,
                    passenger_ids=list(r.passenger_ids),
                    distance_m=r.distance_m,
                    stops_json=[s.model_dump() for s in r.stops],
                    path_json=stop_path,
                    path_is_road=False,
                    depart_hour=0,
                )
            )

        if state.metrics is not None or state.stations:
            session.add(
                MetricsRow(
                    scenario_id=row.id,
                    metrics_json={
                        "metrics": state.metrics.model_dump() if state.metrics else None,
                        "stations": [s.model_dump() for s in state.stations],
                    },
                )
            )

        await session.commit()
        return state


async def _db_clear_bus() -> None:
    schema = get_schema()
    async with SessionLocal() as session:
        await session.execute(text(f'SET search_path TO "{schema}", public'))
        result = await session.execute(
            select(ScenarioRow).where(ScenarioRow.name == BUS_SCENARIO_NAME)
        )
        row = result.scalar_one_or_none()
        if not row:
            return
        await session.execute(delete(RouteRow).where(RouteRow.scenario_id == row.id))
        await session.execute(
            delete(MetricsRow).where(MetricsRow.scenario_id == row.id)
        )
        await session.execute(
            delete(PassengerRow).where(PassengerRow.scenario_id == row.id)
        )
        await session.execute(
            delete(DriverRow).where(DriverRow.scenario_id == row.id)
        )
        row.destination_lat = None
        row.destination_lng = None
        row.updated_at = datetime.now(timezone.utc)
        await session.commit()


async def load_bus_scenario() -> BusScenarioState | None:
    try:
        db_state = await _db_load_bus()
        return db_state
    except Exception as exc:  # noqa: BLE001
        logger.warning("DB unreachable for bus load (%s); using JSON fallback", exc)
        return _load_bus_file()


async def save_bus_scenario(state: BusScenarioState) -> BusScenarioState:
    slim = _slim_bus_routes(state)
    _save_bus_file(slim)
    try:
        saved = await _db_save_bus(slim)
        logger.info(
            "Saved bus scenario «%s» to DB (%s buses, %s passengers, %s routes)",
            BUS_SCENARIO_NAME,
            len(slim.buses),
            len(slim.passengers),
            len(slim.routes),
        )
        return saved
    except Exception as exc:  # noqa: BLE001
        logger.warning("DB unreachable for bus save (%s); kept JSON fallback", exc)
        return slim


async def clear_bus_scenario() -> None:
    _clear_bus_file()
    try:
        await _db_clear_bus()
    except Exception as exc:  # noqa: BLE001
        logger.warning("DB unreachable for bus clear (%s); cleared JSON only", exc)
