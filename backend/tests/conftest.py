# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Shared fixtures: hermetic, offline (scripted model, in-memory store)."""

from __future__ import annotations

import pytest

from app.api.routes import build_router
from app.config import Settings
from app.container import Container
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient


def make_settings(**overrides) -> Settings:
    base = {
        "model_mode": "scripted",  # no Gemini key needed
        "storage": "memory",
        "event_bus": "local",
        "max_retry_count": 3,
    }
    base.update(overrides)
    return Settings(**base)


@pytest.fixture
def settings() -> Settings:
    return make_settings()


@pytest.fixture
def container(settings: Settings) -> Container:
    c = Container(settings)
    c.seed_if_empty()
    return c


@pytest.fixture
async def client(container: Container, settings: Settings):
    app = FastAPI()
    app.state.container = container
    app.include_router(build_router(settings))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


@pytest.fixture
def seeded(container: Container) -> dict:
    """Primary demo facts about the seeded TX-847291."""
    return {
        "transaction_id": "TX-847291",
        "settlement": container.simulator.get_settlement("TX-847291"),
        "ledger": container.simulator.get_ledger_entry("TX-847291"),
    }
