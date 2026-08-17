# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""HTTP API for the dashboard, event publishing and Pub/Sub push."""

from __future__ import annotations

import logging
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app import __version__
from app.api.auth import parse_push_message, require_api_key
from app.container import Container
from app.domain.enums import (
    ActionStatus,
    ActionType,
    AuditAction,
    IncidentStatus,
    InvestigationStatus,
    PolicyDecision,
)
from app.domain.models import Action, PaymentEvent
from app.utils import iso_now, new_id, utcnow

logger = logging.getLogger(__name__)

_ACTIVE_INCIDENT_STATUSES = {
    IncidentStatus.OPEN.value,
    IncidentStatus.INVESTIGATING.value,
    IncidentStatus.REMEDIATING.value,
    IncidentStatus.AWAITING_APPROVAL.value,
}


class EventRequest(BaseModel):
    event_type: str
    transaction_id: str
    event_id: Optional[str] = None
    source: str = "web-ui"
    payload: dict[str, Any] = Field(default_factory=dict)


class ApproveRequest(BaseModel):
    note: str = "Approved by operator"


def _container(request: Request) -> Container:
    return request.app.state.container


def build_router(settings: Any) -> APIRouter:
    router = APIRouter()
    api_key_dep = require_api_key(settings)

    # ------------------------------------------------------------------
    # health
    # ------------------------------------------------------------------
    @router.get("/api/health")
    async def health(request: Request) -> dict[str, Any]:
        c = _container(request)
        return {
            "status": "ok",
            "service": "trace",
            "version": __version__,
            "model_mode": c.settings.effective_model_mode,
            "gemini_model": c.settings.gemini_model,
            "storage": c.settings.storage,
            "event_bus": c.settings.event_bus,
            "timestamp": iso_now(),
        }

    # ------------------------------------------------------------------
    # event publishing (dashboard "trigger" + simulator)
    # ------------------------------------------------------------------
    @router.post("/api/events", dependencies=[Depends(api_key_dep)])
    async def publish_event(body: EventRequest, request: Request) -> dict[str, Any]:
        c = _container(request)
        event = PaymentEvent(
            event_id=body.event_id or new_id("evt"),
            event_type=body.event_type,
            transaction_id=body.transaction_id,
            source=body.source,
            payload=body.payload,
        )
        if c.settings.event_bus == "pubsub":
            c.event_bus.publish(event)
            return {"status": "published", "event_id": event.event_id}
        result = await c.event_handler.handle(event)
        if result.status == "invalid":
            raise HTTPException(status_code=400, detail=result.message)
        if result.status == "error":
            raise HTTPException(status_code=500, detail=result.message)
        return result.to_dict()

    # ------------------------------------------------------------------
    # incidents
    # ------------------------------------------------------------------
    @router.get("/api/incidents", dependencies=[Depends(api_key_dep)])
    async def list_incidents(
        request: Request,
        limit: int = 100,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> dict[str, Any]:
        c = _container(request)
        items = c.store.list_incidents(limit=limit, offset=offset, status=status)
        return {"incidents": [i.model_dump(mode="json") for i in items]}

    @router.get("/api/incidents/{incident_id}", dependencies=[Depends(api_key_dep)])
    async def get_incident(incident_id: str, request: Request) -> dict[str, Any]:
        c = _container(request)
        incident = c.store.get_incident(incident_id)
        if incident is None:
            raise HTTPException(status_code=404, detail="Incident not found")
        inv = c.store.get_investigation(incident.investigation_id) if incident.investigation_id else None
        return {
            "incident": incident.model_dump(mode="json"),
            "investigation": inv.model_dump(mode="json") if inv else None,
        }

    # ------------------------------------------------------------------
    # investigations
    # ------------------------------------------------------------------
    @router.get("/api/investigations", dependencies=[Depends(api_key_dep)])
    async def list_investigations(
        request: Request,
        limit: int = 100,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> dict[str, Any]:
        c = _container(request)
        items = c.store.list_investigations(limit=limit, offset=offset, status=status)
        return {"investigations": [i.model_dump(mode="json") for i in items]}

    @router.get("/api/investigations/{investigation_id}", dependencies=[Depends(api_key_dep)])
    async def investigation_detail(investigation_id: str, request: Request) -> dict[str, Any]:
        c = _container(request)
        inv = c.store.get_investigation(investigation_id)
        if inv is None:
            raise HTTPException(status_code=404, detail="Investigation not found")
        incident = c.store.get_incident(inv.incident_id) if inv.incident_id else None
        actions = c.store.list_actions(inv.investigation_id)
        audit = c.store.list_audit(investigation_id=inv.investigation_id, limit=200)
        tx = c.simulator.get_transaction(inv.transaction_id)
        return {
            "investigation": inv.model_dump(mode="json"),
            "incident": incident.model_dump(mode="json") if incident else None,
            "actions": [a.model_dump(mode="json") for a in actions],
            "audit": [a.model_dump(mode="json") for a in audit],
            "transaction": tx.model_dump(mode="json") if tx else None,
        }

    # ------------------------------------------------------------------
    # transactions
    # ------------------------------------------------------------------
    @router.get("/api/transactions", dependencies=[Depends(api_key_dep)])
    async def list_transactions(
        request: Request,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        c = _container(request)
        items = c.store.list_transactions(limit=limit, offset=offset)
        return {"transactions": [i.model_dump(mode="json") for i in items]}

    @router.get("/api/transactions/{transaction_id}", dependencies=[Depends(api_key_dep)])
    async def transaction_detail(transaction_id: str, request: Request) -> dict[str, Any]:
        c = _container(request)
        tx = c.simulator.get_transaction(transaction_id)
        if tx is None:
            raise HTTPException(status_code=404, detail="Transaction not found")
        ledger = c.simulator.get_ledger_entry(transaction_id)
        settlement = c.simulator.get_settlement(transaction_id)
        webhooks = c.simulator.get_webhook_events(transaction_id)
        logs = c.simulator.search_logs(transaction_id, limit=50)
        incidents = c.store.list_incidents(limit=20)
        incidents = [i for i in incidents if i.transaction_id == transaction_id]
        return {
            "transaction": tx.model_dump(mode="json"),
            "ledger_entry": ledger.model_dump(mode="json") if ledger else None,
            "settlement": settlement.model_dump(mode="json") if settlement else None,
            "webhook_events": [w.model_dump(mode="json") for w in webhooks],
            "logs": [l.model_dump(mode="json") for l in logs],
            "incidents": [i.model_dump(mode="json") for i in incidents],
        }

    # ------------------------------------------------------------------
    # audit trail
    # ------------------------------------------------------------------
    @router.get("/api/audit", dependencies=[Depends(api_key_dep)])
    async def list_audit(
        request: Request,
        limit: int = 200,
        investigation_id: Optional[str] = None,
        transaction_id: Optional[str] = None,
    ) -> dict[str, Any]:
        c = _container(request)
        items = c.store.list_audit(
            limit=limit, investigation_id=investigation_id, transaction_id=transaction_id
        )
        return {"audit_events": [a.model_dump(mode="json") for a in items]}

    # ------------------------------------------------------------------
    # dashboard summary
    # ------------------------------------------------------------------
    @router.get("/api/dashboard/summary", dependencies=[Depends(api_key_dep)])
    async def dashboard_summary(request: Request) -> dict[str, Any]:
        c = _container(request)
        incidents = c.store.list_incidents(limit=500)
        audit = c.store.list_audit(limit=500)
        events = c.store.list_events(limit=500)

        resolved = [i for i in incidents if i.status == IncidentStatus.RESOLVED.value]
        failed = [
            i
            for i in incidents
            if i.status
            in (
                IncidentStatus.REMEDIATION_FAILED.value,
                IncidentStatus.VERIFICATION_FAILED.value,
            )
        ]
        denied = [i for i in incidents if i.status == IncidentStatus.DENIED.value]
        awaiting = [i for i in incidents if i.status == IncidentStatus.AWAITING_APPROVAL.value]
        active = [i for i in incidents if i.status in _ACTIVE_INCIDENT_STATUSES]

        avg_resolution_seconds = None
        durations = [
            (i.resolved_at - i.created_at).total_seconds()
            for i in resolved
            if i.resolved_at
        ]
        if durations:
            avg_resolution_seconds = round(sum(durations) / len(durations), 1)

        autonomous_actions = sum(
            1
            for e in audit
            if e.action
            in (
                AuditAction.REMEDIATION_COMPLETED.value,
                AuditAction.REMEDIATION_STARTED.value,
            )
        )
        investigations = c.store.list_investigations(limit=8)
        return {
            "active_incidents": len(active),
            "resolved_incidents": len(resolved),
            "failed_incidents": len(failed),
            "denied_incidents": len(denied),
            "awaiting_approval": len(awaiting),
            "avg_resolution_seconds": avg_resolution_seconds,
            "autonomous_actions": autonomous_actions,
            "human_approvals_required": len(awaiting),
            "events_processed": len(events),
            "recent_investigations": [i.model_dump(mode="json") for i in investigations],
            "runtime": {
                "model_mode": c.settings.effective_model_mode,
                "storage": c.settings.storage,
                "event_bus": c.settings.event_bus,
                "gemini_model": c.settings.gemini_model,
            },
        }

    # ------------------------------------------------------------------
    # human-in-the-loop approval
    # ------------------------------------------------------------------
    @router.post("/api/approvals/{incident_id}/approve", dependencies=[Depends(api_key_dep)])
    async def approve_remediation(
        incident_id: str, body: ApproveRequest, request: Request
    ) -> dict[str, Any]:
        """Human override: approve and execute the recommended remediation.

        This is the human-in-the-loop path. The agent is NOT allowed to
        execute here - a human explicitly authorized it, and everything is
        recorded (actor=human) in the audit trail.
        """
        c = _container(request)
        incident = c.store.get_incident(incident_id)
        if incident is None:
            raise HTTPException(status_code=404, detail="Incident not found")
        if incident.status != IncidentStatus.AWAITING_APPROVAL.value:
            raise HTTPException(
                status_code=409,
                detail=f"Incident is not awaiting approval (status={incident.status})",
            )
        inv = c.store.get_investigation(incident.investigation_id) if incident.investigation_id else None
        if inv is None:
            raise HTTPException(status_code=409, detail="No investigation linked to incident")

        tx_id = incident.transaction_id
        key = f"approve-{tx_id}-{inv.investigation_id[-8:]}"

        action = Action(
            action_id=new_id("act"),
            investigation_id=inv.investigation_id,
            transaction_id=tx_id,
            action_type=ActionType.SETTLEMENT_RETRY.value,
            status=ActionStatus.PENDING.value,
            idempotency_key=key,
            payload={"transaction_id": tx_id, "idempotency_key": key, "approved_by": "human", "note": body.note},
        )
        c.store.create_action(action)
        c.audit.record(
            AuditAction.REMEDIATION_STARTED.value,
            actor="human",
            resource_type="action",
            resource_id=action.action_id,
            investigation_id=inv.investigation_id,
            transaction_id=tx_id,
            detail={"reason": "HUMAN_APPROVAL", "note": body.note, "idempotency_key": key},
        )

        outcome = c.simulator.retry_settlement(tx_id, key)
        action.result = outcome
        if outcome["status"] == "success":
            action.status = ActionStatus.SUCCEEDED.value
            action.completed_at = utcnow()
            c.store.update_action(action)
            c.audit.record(
                AuditAction.REMEDIATION_COMPLETED.value,
                actor="human",
                resource_type="action",
                resource_id=action.action_id,
                investigation_id=inv.investigation_id,
                transaction_id=tx_id,
                detail={"reason": "HUMAN_APPROVAL", "outcome": outcome},
            )
        else:
            action.status = ActionStatus.FAILED.value
            action.error = outcome.get("message")
            action.completed_at = utcnow()
            c.store.update_action(action)
            c.audit.record(
                AuditAction.REMEDIATION_FAILED.value,
                actor="human",
                resource_type="action",
                resource_id=action.action_id,
                investigation_id=inv.investigation_id,
                transaction_id=tx_id,
                detail={"reason": "HUMAN_APPROVAL", "error": outcome.get("error")},
            )

        verification = c.simulator.verify_transaction_state(tx_id)
        inv.verification = verification
        inv.completed_at = utcnow()
        if outcome["status"] == "success" and verification.get("consistent"):
            inv.status = InvestigationStatus.COMPLETED.value
            inv.final_status = "RESOLVED"
            incident.status = IncidentStatus.RESOLVED.value
            incident.resolved_at = utcnow()
            c.audit.record(
                AuditAction.INCIDENT_RESOLVED.value,
                actor="human",
                resource_type="incident",
                resource_id=incident.incident_id,
                investigation_id=inv.investigation_id,
                transaction_id=tx_id,
                detail={"reason": "HUMAN_APPROVAL", "message": verification.get("message")},
            )
        else:
            inv.status = InvestigationStatus.COMPLETED.value
            inv.final_status = "VERIFICATION_FAILED" if verification.get("consistent") is False else "REMEDIATION_FAILED"
            incident.status = (
                IncidentStatus.VERIFICATION_FAILED.value
                if verification.get("consistent") is False
                else IncidentStatus.REMEDIATION_FAILED.value
            )
            c.audit.record(
                AuditAction.INCIDENT_FAILED.value,
                actor="human",
                resource_type="incident",
                resource_id=incident.incident_id,
                investigation_id=inv.investigation_id,
                transaction_id=tx_id,
                detail={"reason": inv.final_status, "message": outcome.get("message")},
            )
        c.store.update_investigation(inv)
        c.store.update_incident(incident)
        c.tool_factory.create_investigation_report(inv.investigation_id)
        return {
            "status": "success",
            "investigation_id": inv.investigation_id,
            "final_status": inv.final_status,
            "verification": verification,
        }

    # ------------------------------------------------------------------
    # Pub/Sub push subscription endpoint
    # ------------------------------------------------------------------
    @router.post("/pubsub/push")
    async def pubsub_push(body: dict[str, Any], request: Request) -> dict[str, Any]:
        from app.api.auth import verify_push_request

        await verify_push_request(request, settings)
        data = parse_push_message(body)
        c = _container(request)
        try:
            event = PaymentEvent.model_validate(data)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Invalid push event payload: %s", exc)
            raise HTTPException(status_code=400, detail=f"Invalid event payload: {exc}") from exc
        result = await c.event_handler.handle(event)
        if result.status in ("processed", "duplicate"):
            return result.to_dict()
        raise HTTPException(status_code=500, detail=result.message)

    return router
