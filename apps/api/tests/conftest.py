"""Pytest path bootstrap."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def _stub_db_for_api_tests(monkeypatch):
    """Unit tests must not require a live Postgres instance."""

    async def ping_db() -> bool:
        return True

    async def load_scenario():
        return None

    async def _noop(*_args, **_kwargs):
        return None

    monkeypatch.setattr("app.main.ping_db", ping_db)
    monkeypatch.setattr("app.services.storage.load_scenario", load_scenario)
    monkeypatch.setattr("app.services.storage.save_scenario", _noop)
    monkeypatch.setattr("app.services.storage.save_bus_scenario", _noop)
