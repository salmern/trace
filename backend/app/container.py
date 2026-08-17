# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Dependency wiring: settings -> store -> services -> agent -> app.

Tests build their own container with an in-memory store and scripted
model; the deployed app uses Firestore + Pub/Sub + Gemini. Everything is
env-driven (see app/config.py).
"""

from __future__ import annotations

import logging
from typing import Any

from app.agents.orchestrator import TraceOrchestrator
from app.agents.workflow import TraceWorkflowBuilder
from app.config import Settings, get_settings
from app.events.handler import EventHandler
from app.policies import SafetyPolicy
from app.repositories.base import PaymentDataStore, TraceStore
from app.repositories.firestore import FirestoreStore
from app.repositories.inmemory import InMemoryStore
from app.services.audit import AuditService
from app.services.event_bus import EventBus, build_event_bus
from app.services.simulator import (
    MockSettlementProvider,
    PaymentSimulator,
    seed_demo_data,
)
from app.tools.tools import ToolFactory

logger = logging.getLogger(__name__)


def build_store(settings: Settings) -> TraceStore:
    if settings.storage == "firestore":
        logger.info("Using Firestore store (project=%s)", settings.google_cloud_project)
        return FirestoreStore(
            project=settings.google_cloud_project,
            database=settings.firestore_database,
            emulator_host=settings.firestore_emulator_host,
        )
    logger.info("Using in-memory store")
    return InMemoryStore()


class Container:
    """Composes the TRACE backend from the configured parts."""

    def __init__(
        self,
        settings: Settings | None = None,
        provider: Any = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.store: TraceStore = build_store(self.settings)
        self.audit = AuditService(self.store)
        self.simulator = PaymentSimulator(
            self.store,
            provider=provider or MockSettlementProvider(),
            max_retry_count=self.settings.max_retry_count,
        )
        self.policy = SafetyPolicy(self.store, max_retry_count=self.settings.max_retry_count)
        self.tool_factory = ToolFactory(self.simulator, self.store, self.audit, self.policy)
        self.workflow_builder = TraceWorkflowBuilder(
            self.tool_factory,
            self.simulator,
            self.store,
            self.audit,
            self.policy,
            self.settings,
        )
        self.orchestrator = TraceOrchestrator(
            self.workflow_builder, self.store, self.audit, self.settings
        )
        self.event_handler = EventHandler(
            self.store, self.simulator, self.audit, self.orchestrator, self.settings
        )
        self.event_bus: EventBus = build_event_bus(self.settings)

    # -- lifecycle -----------------------------------------------------------
    def seed_if_empty(self) -> None:
        if not self.store.list_transactions(limit=1):
            seed_demo_data(self.simulator)
            logger.info("Seeded demo payment data")

    def start_consuming(self) -> None:
        self.event_bus.start_consuming(self.event_handler.handle_sync)

    def close(self) -> None:
        try:
            self.event_bus.close()
        except Exception:  # noqa: BLE001
            logger.warning("Error closing event bus", exc_info=True)
