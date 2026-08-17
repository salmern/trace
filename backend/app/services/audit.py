# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Audit service - every significant operation writes an audit event.

The same events double as the per-investigation timeline shown in the
dashboard (``AuditAction`` codes like INVESTIGATION_STARTED,
REMEDIATION_COMPLETED, INCIDENT_RESOLVED).
"""

from __future__ import annotations

from typing import Any, Optional

from app.domain.models import AuditEvent
from app.repositories.base import TraceStore
from app.utils import new_id


class AuditService:
    def __init__(self, store: TraceStore) -> None:
        self._store = store

    def record(
        self,
        action: str,
        *,
        actor: str = "trace",
        resource_type: str = "",
        resource_id: str = "",
        investigation_id: Optional[str] = None,
        transaction_id: Optional[str] = None,
        run_id: Optional[str] = None,
        detail: Optional[dict[str, Any]] = None,
    ) -> AuditEvent:
        event = AuditEvent(
            audit_id=new_id("aud"),
            actor=actor,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            investigation_id=investigation_id,
            transaction_id=transaction_id,
            run_id=run_id,
            detail=detail or {},
        )
        self._store.create_audit(event)
        # Mirror significant milestones onto the investigation timeline so
        # the UI can render the live investigation without joining tables.
        if investigation_id and action in _TIMELINE_ACTIONS:
            try:
                self._store.append_timeline(
                    investigation_id,
                    code=action,
                    message=action.replace("_", " ").title(),
                    detail=detail or {},
                )
            except KeyError:
                pass  # investigation not yet created (e.g. EVENT_RECEIVED)
        return event


#: Audit actions that surface as timeline entries on the investigation.
_TIMELINE_ACTIONS = {
    "EVENT_RECEIVED",
    "INVESTIGATION_STARTED",
    "TRANSACTION_RETRIEVED",
    "LEDGER_CHECKED",
    "SETTLEMENT_CHECKED",
    "WEBHOOK_CHECKED",
    "LOGS_ANALYZED",
    "EVIDENCE_CORRELATED",
    "ROOT_CAUSE_IDENTIFIED",
    "SAFETY_POLICY_EVALUATED",
    "REMEDIATION_STARTED",
    "REMEDIATION_COMPLETED",
    "REMEDIATION_FAILED",
    "HUMAN_APPROVAL_REQUESTED",
    "REMEDIATION_DENIED",
    "VERIFICATION_STARTED",
    "VERIFICATION_COMPLETED",
    "INCIDENT_RESOLVED",
    "INVESTIGATION_COMPLETED",
    "REPORT_CREATED",
}
