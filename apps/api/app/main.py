"""
ورود API پروژه RouteOptimization.

مسیرهای مهم API:
- POST /optimize        → run_optimize (تاکسی / MDVRP)
- POST /optimize-bus    → run_bus_optimize (اتوبوس / خوشه+ایستگاه)
- POST /route-geometry  → فقط شکل جاده یک مسیر
- GET/PUT/DELETE /scenario → ذخیره/خواندن سناریو
- GET /health           → وضعیت DB و تعداد داده
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError

from app.db import get_database_url, get_schema, ping_db
from app.models import (
    BusOptimizeRequest,
    BusOptimizeResponse,
    BusScenarioState,
    OptimizeRequest,
    OptimizeResponse,
    RouteGeometryRequest,
    RouteGeometryResponse,
    ScenarioState,
)
from app.services import storage as scenario_storage
from app.services.bus_optimize import run_bus_optimize
from app.services.optimize import run_optimize
from app.services.osrm import fetch_osrm_route

logging.basicConfig(level=logging.INFO)

app = FastAPI(
    title="RouteOptimization",
    version="1.0.0",
    description="Multi-depot VRP passenger allocation with OR-Tools",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def on_startup() -> None:
    ok = await ping_db()
    host = get_database_url().split("@")[-1]
    logging.info(
        "DB ping=%s url_host=%s schema=%s",
        ok,
        host,
        get_schema(),
    )
    if ok:
        try:
            await scenario_storage.ensure_schema()
        except Exception:  # noqa: BLE001
            logging.exception("ensure_schema failed (non-fatal)")


@app.get("/health")
async def health() -> dict[str, object]:
    db_ok = await ping_db()
    scenario = await scenario_storage.load_scenario()
    n_d = len(scenario.drivers) if scenario else 0
    n_p = len(scenario.passengers) if scenario else 0
    n_r = len(scenario.routes) if scenario else 0
    return {
        "status": "ok" if db_ok else "degraded",
        "database": db_ok,
        "schema": get_schema(),
        "scenario": {
            "drivers": n_d,
            "passengers": n_p,
            "routes": n_r,
        },
    }


@app.post("/optimize", response_model=OptimizeResponse)
async def optimize(req: OptimizeRequest) -> OptimizeResponse:
    """حل + ذخیرهٔ خودکار نتیجه با عنوان رفت/برگشت."""
    try:
        result = await run_optimize(req)
        if result.status == "ok":
            try:
                direction = getattr(req, "direction", None) or "to_work"
                # مسیر رفت بدون ساعت؛ مسیر برگشت فقط با depart_hour ۱۶/۱۸
                routes = result.routes
                if direction == "to_home":
                    routes = [
                        r
                        for r in routes
                        if r.depart_hour in (16, 18)
                    ]
                else:
                    routes = [
                        r.model_copy(update={"depart_hour": None})
                        for r in routes
                    ]
                await scenario_storage.save_scenario(
                    ScenarioState(
                        drivers=req.drivers,
                        passengers=req.passengers,
                        destination=req.destination,
                        routes=routes,
                        metrics=result.metrics,
                        direction=direction,
                    )
                )
            except Exception:  # noqa: BLE001
                logging.exception("persist after optimize failed (non-fatal)")
        return result
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    except Exception as exc:  # noqa: BLE001
        logging.exception("optimize failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/optimize-bus", response_model=BusOptimizeResponse)
async def optimize_bus(req: BusOptimizeRequest) -> BusOptimizeResponse:
    """خوشه‌بندی مسافر، تعیین ایستگاه، تخصیص اتوبوس (ظرفیت ۴۴) + ذخیره در DB."""
    try:
        result = await run_bus_optimize(req)
        if result.status == "ok":
            try:
                await scenario_storage.save_bus_scenario(
                    BusScenarioState(
                        buses=req.buses,
                        passengers=req.passengers,
                        destination=req.destination,
                        routes=result.routes,
                        stations=result.stations,
                        metrics=result.metrics,
                    )
                )
            except Exception:  # noqa: BLE001
                logging.exception("persist after optimize-bus failed (non-fatal)")
        return result
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    except Exception as exc:  # noqa: BLE001
        logging.exception("optimize-bus failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/route-geometry", response_model=RouteGeometryResponse)
async def route_geometry(req: RouteGeometryRequest) -> RouteGeometryResponse:
    """Lazy OSRM road geometry for one selected driver path."""
    if len(req.stops) < 2:
        raise HTTPException(status_code=422, detail="need at least 2 stops")
    geom = await fetch_osrm_route(req.stops)
    if geom and len(geom) >= 2:
        return RouteGeometryResponse(path=geom, path_is_road=True)
    return RouteGeometryResponse(path=req.stops, path_is_road=False)


@app.get("/scenario", response_model=ScenarioState)
async def get_scenario(direction: str = "to_work") -> ScenarioState:
    if direction not in ("to_work", "to_home"):
        direction = "to_work"
    state = await scenario_storage.load_scenario(direction)
    return state or ScenarioState(direction=direction)  # type: ignore[arg-type]


@app.put("/scenario", response_model=ScenarioState)
async def put_scenario(state: ScenarioState) -> ScenarioState:
    """ذخیره با عنوان رفت یا برگشت بر اساس state.direction."""
    try:
        return await scenario_storage.save_scenario(state)
    except Exception as exc:  # noqa: BLE001
        logging.exception("save scenario failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.delete("/scenario")
async def delete_scenario(direction: str = "to_work") -> dict[str, str]:
    if direction not in ("to_work", "to_home"):
        direction = "to_work"
    try:
        await scenario_storage.clear_scenario(direction)
        return {"status": "cleared", "direction": direction}
    except Exception as exc:  # noqa: BLE001
        logging.exception("clear scenario failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/scenario-bus", response_model=BusScenarioState)
async def get_bus_scenario() -> BusScenarioState:
    state = await scenario_storage.load_bus_scenario()
    return state or BusScenarioState()


@app.put("/scenario-bus", response_model=BusScenarioState)
async def put_bus_scenario(state: BusScenarioState) -> BusScenarioState:
    """ذخیره سناریوی اتوبوس با عنوان «اتوبوس» در دیتابیس."""
    try:
        return await scenario_storage.save_bus_scenario(state)
    except Exception as exc:  # noqa: BLE001
        logging.exception("save bus scenario failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.delete("/scenario-bus")
async def delete_bus_scenario() -> dict[str, str]:
    try:
        await scenario_storage.clear_bus_scenario()
        return {"status": "cleared", "fleet": "bus"}
    except Exception as exc:  # noqa: BLE001
        logging.exception("clear bus scenario failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc
