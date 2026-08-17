# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Idempotent event handler.

Pipeline for an inbound payment event:
    validate -> dedup -> record -> incident -> investigation -> run workflow

Idempotency: the event_id is checked BEFORE any work happens. A
redelivered event (Pub/Sub at-least-once) is skipped and recorded as
EVENT_DUPLICATE. If a previous delivery crashed mid-run (event stored but
not processed), the event is re-processed; remediation itself is further
guarded by the retry tool's idempotency key + action record.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

from app.agents.orchestrator import TraceOrchestrator
from app.config import Settings
from app.domain.enums import (
    AuditAction,
    EventType,
    IncidentStatus,
    InvestigationStatus,
)
from app.domain.models import Incident, Investigation, PaymentEvent, StoredEvent
from app.repositories.base import TraceStore
from app.services.audit import AuditService
from app.services.event_bus import HandleResult
from app.services.simulator import PaymentSimulator
from app.utils import new_id

logger = logging.getLogger(__name__)

_KNOWN_EVENT_TYPES = {e.value for e in EventType}


class EventHandler:
    def __init__(
        self,
        store: TraceStore,
        simulator: PaymentSimulator,
        audit: AuditService,
        orchestrator: TraceOrchestrator,
        settings: Settings,
    ) -> None:
        self.store = store
        self.simulator = simulator
        self.audit = audit
        self.orchestrator = orchestrator
        self.settings = settings

    async def handle(self, event: PaymentEvent) -> HandleResult:
        # 1. validate -------------------------------------------------------
        if event.event_type not in _KNOWN_EVENT_TYPES:
            return HandleResult("invalid", message=f"Unknown event_type: {event.event_type}")
        if not event.transaction_id or self.simulator.get_transaction(event.transaction_id) is None:
            return HandleResult(
                "invalid",
                message=f"Unknown transaction_id: {event.transaction_id}",
            )

        # 2. dedup ------------------------------------------------------------
        existing = self.store.get_event(event.event_id)
        if existing and existing.processed:
            self.audit.record(
                AuditAction.EVENT_DUPLICATE.value,
                resource_type="event",
                resource_id=event.event_id,
                transaction_id=event.transaction_id,
                investigation_id=existing.investigation_id,
                detail={"message": "Duplicate event delivery skipped (idempotency)"},
            )
            return HandleResult(
                "duplicate",
                investigation_id=existing.investigation_id,
                message="Duplicate event - already processed",
            )
        if existing is None:
            self.store.save_event(
                StoredEvent(
                    event_id=event.event_id,
                    event_type=event.event_type,
                    transaction_id=event.transaction_id,
                )
            )
        self.audit.record(
            AuditAction.EVENT_RECEIVED.value,
            resource_type="event",
            resource_id=event.event_id,
            transaction_id=event.transaction_id,
            detail={"event_type": event.event_type, "source": event.source},
        )

        # 3. incident -----------------------------------------------------------
        incident = self.store.find_open_incident(event.transaction_id, event.event_type)
        if incident is None:
            settlement = self.simulator.get_settlement(event.transaction_id)
            incident = Incident(
                incident_id=new_id("inc"),
                event_id=event.event_id,
                event_type=event.event_type,
                transaction_id=event.transaction_id,
                status=IncidentStatus.OPEN.value,
                failure_reason=(
                    event.payload.get("failure_reason")
                    or (settlement.failure_reason if settlement else None)
                ),
            )
            self.store.create_incident(incident)

        # 4. investigation --------------------------------------------------------
        inv = Investigation(
            investigation_id=new_id("inv"),
            incident_id=incident.incident_id,
            transaction_id=event.transaction_id,
            status=InvestigationStatus.RUNNING.value,
            trigger=event.model_dump(mode="json"),
        )
        self.store.create_investigation(inv)
        incident.investigation_id = inv.investigation_id
        self.store.update_incident(incident)

        stored = self.store.get_event(event.event_id)
        if stored:
            stored.investigation_id = inv.investigation_id
            self.store.save_event(stored)

        # 5. run the autonomous workflow -----------------------------------------
        try:
            await self.orchestrator.run_investigation(
                event, inv.investigation_id, incident.incident_id
            )
        except Exception as exc:  # noqa: BLE001 - never lose an event silently
            logger.exception("Workflow run failed for event %s", event.event_id)
            inv = self.store.get_investigation(inv.investigation_id)
            if inv:
                inv.status = InvestigationStatus.FAILED.value
                inv.error = str(exc)
                inv.completed_at = _now()
                self.store.update_investigation(inv)
            self.audit.record(
                AuditAction.INCIDENT_FAILED.value,
                resource_type="incident",
                resource_id=incident.incident_id,
                investigation_id=inv.investigation_id if inv else None,
                transaction_id=event.transaction_id,
                detail={"reason": "WORKFLOW_ERROR", "error": str(exc)},
            )
            return HandleResult("error", message=str(exc))

        stored = self.store.get_event(event.event_id)
        if stored:
            stored.processed = True
            self.store.save_event(stored)
        return HandleResult(
            "processed",
            investigation_id=inv.investigation_id,
            incident_id=incident.incident_id,
        )

    def handle_sync(self, event: PaymentEvent) -> HandleResult:
        """Synchronous entry point (pull consumer, CLI)."""
        return asyncio.run(self.handle(event))


def _now():
    from app.utils import utcnow

    return utcnow()
