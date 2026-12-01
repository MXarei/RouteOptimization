"""FastAPI entrypoint for the driver route optimizer."""

from __future__ import annotations

import logging

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError

from app.models import OptimizeRequest, OptimizeResponse
from app.services.optimize import run_optimize

logging.basicConfig(level=logging.INFO)

app = FastAPI(
    title="Driver Route Optimizer",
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


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/optimize", response_model=OptimizeResponse)
async def optimize(req: OptimizeRequest) -> OptimizeResponse:
    try:
        # Pydantic already enforces |P|==3*|D|
        return await run_optimize(req)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    except Exception as exc:  # noqa: BLE001
        logging.exception("optimize failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc
