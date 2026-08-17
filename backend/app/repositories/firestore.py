# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Firestore-backed implementation of the repository interfaces.

Used in production on Google Cloud (and with the Firestore emulator for
local testing of the GCP path). Collection names match the data model:

    transactions, ledger_entries, settlements, webhook_events,
    payment_logs, incidents, investigations, audit_logs,
    agent_runs, actions, events

Datetimes round-trip natively as Firestore timestamps. Queries are kept
simple (no compound indexes required beyond single-field ordering).
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Optional

from app.domain.models import (
    Action,
    AgentRun,
    AuditEvent,
    Incident,
    Investigation,
    LedgerEntry,
    PaymentLog,
    Settlement,
    StoredEvent,
    TimelineEntry,
    Transaction,
    WebhookEvent,
)
from app.repositories.base import PaymentDataStore, TraceStore

COLLECTIONS = {
    "transactions": Transaction,
    "ledger_entries": LedgerEntry,
    "settlements": Settlement,
    "webhook_events": WebhookEvent,
    "payment_logs": PaymentLog,
    "incidents": Incident,
    "investigations": Investigation,
    "audit_logs": AuditEvent,
    "agent_runs": AgentRun,
    "actions": Action,
    "events": StoredEvent,
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


class FirestoreStore(PaymentDataStore, TraceStore):
    def __init__(self, project: str = "", database: str = "(default)", emulator_host: str = "") -> None:
        if emulator_host:
            os.environ["FIRESTORE_EMULATOR_HOST"] = emulator_host
        from google.cloud import firestore

        kwargs: dict[str, Any] = {"database": database}
        if project:
            kwargs["project"] = project
        self._client = firestore.Client(**kwargs)
        self._cols = {name: self._client.collection(name) for name in COLLECTIONS}

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _set(self, collection: str, doc_id: str, model: Any) -> Any:
        data = model.model_dump(mode="python")
        self._cols[collection].document(doc_id).set(data, merge=True)
        return model

    def _get(self, collection: str, doc_id: str) -> Optional[Any]:
        snap = self._cols[collection].document(doc_id).get()
        if not snap.exists:
            return None
        return COLLECTIONS[collection].model_validate(snap.to_dict())

    def _list(self, collection: str, order_by: str, limit: int, offset: int) -> list[Any]:
        docs = (
            self._cols[collection].order_by(order_by, direction="DESCENDING").limit(limit + offset).get()
        )
        items = [COLLECTIONS[collection].model_validate(d.to_dict()) for d in docs]
        return items[offset:]

    # ------------------------------------------------------------------
    # payment data
    # ------------------------------------------------------------------
    def get_transaction(self, transaction_id: str) -> Optional[Transaction]:
        return self._get("transactions", transaction_id)

    def list_transactions(self, limit: int = 100, offset: int = 0) -> list[Transaction]:
        return self._list("transactions", "created_at", limit, offset)

    def upsert_transaction(self, tx: Transaction) -> Transaction:
        return self._set("transactions", tx.transaction_id, tx)

    def get_ledger_entry(self, transaction_id: str) -> Optional[LedgerEntry]:
        return self._get("ledger_entries", transaction_id)

    def upsert_ledger_entry(self, entry: LedgerEntry) -> LedgerEntry:
        return self._set("ledger_entries", entry.transaction_id, entry)

    def get_settlement(self, transaction_id: str) -> Optional[Settlement]:
        return self._get("settlements", transaction_id)

    def upsert_settlement(self, settlement: Settlement) -> Settlement:
        return self._set("settlements", settlement.transaction_id, settlement)

    def list_webhook_events(self, transaction_id: str) -> list[WebhookEvent]:
        docs = self._cols["webhook_events"].where("transaction_id", "==", transaction_id).get()
        return [WebhookEvent.model_validate(d.to_dict()) for d in docs]

    def upsert_webhook_event(self, event: WebhookEvent) -> WebhookEvent:
        return self._set("webhook_events", f"{event.transaction_id}-{event.event_name}", event)

    def search_logs(
        self,
        transaction_id: str,
        limit: int = 50,
        source: Optional[str] = None,
        level: Optional[str] = None,
        since: Optional[datetime] = None,
    ) -> list[PaymentLog]:
        docs = self._cols["payment_logs"].where("transaction_id", "==", transaction_id).get()
        logs = [PaymentLog.model_validate(d.to_dict()) for d in docs]
        logs.sort(key=lambda l: l.timestamp, reverse=True)
        result = []
        for log in logs:
            if source and log.source != source:
                continue
            if level and log.level != level:
                continue
            if since and log.timestamp < since:
                continue
            result.append(log)
            if len(result) >= limit:
                break
        return result

    def append_log(self, log: PaymentLog) -> PaymentLog:
        return self._set("payment_logs", log.log_id, log)

    # ------------------------------------------------------------------
    # incidents
    # ------------------------------------------------------------------
    def create_incident(self, incident: Incident) -> Incident:
        return self._set("incidents", incident.incident_id, incident)

    def get_incident(self, incident_id: str) -> Optional[Incident]:
        return self._get("incidents", incident_id)

    def update_incident(self, incident: Incident) -> Incident:
        incident.updated_at = _now()
        return self._set("incidents", incident.incident_id, incident)

    def list_incidents(self, limit: int = 100, offset: int = 0, status: Optional[str] = None) -> list[Incident]:
        items = self._list("incidents", "created_at", limit + 50, 0)
        if status:
            items = [i for i in items if i.status == status]
        return items[offset : offset + limit]

    def find_open_incident(self, transaction_id: str, event_type: str) -> Optional[Incident]:
        docs = (
            self._cols["incidents"]
            .where("transaction_id", "==", transaction_id)
            .where("event_type", "==", event_type)
            .get()
        )
        for d in docs:
            inc = Incident.model_validate(d.to_dict())
            if inc.status in ("OPEN", "INVESTIGATING", "AWAITING_APPROVAL", "REMEDIATING"):
                return inc
        return None

    # ------------------------------------------------------------------
    # investigations
    # ------------------------------------------------------------------
    def create_investigation(self, inv: Investigation) -> Investigation:
        return self._set("investigations", inv.investigation_id, inv)

    def get_investigation(self, investigation_id: str) -> Optional[Investigation]:
        return self._get("investigations", investigation_id)

    def update_investigation(self, inv: Investigation) -> Investigation:
        return self._set("investigations", inv.investigation_id, inv)

    def list_investigations(self, limit: int = 100, offset: int = 0, status: Optional[str] = None) -> list[Investigation]:
        items = self._list("investigations", "started_at", limit + 50, 0)
        if status:
            items = [i for i in items if i.status == status]
        return items[offset : offset + limit]

    def append_timeline(
        self,
        investigation_id: str,
        code: str,
        message: str,
        detail: Optional[dict[str, Any]] = None,
    ) -> Investigation:
        inv = self.get_investigation(investigation_id)
        if inv is None:
            raise KeyError(investigation_id)
        inv.timeline.append(TimelineEntry(code=code, message=message, detail=detail or {}))
        return self.update_investigation(inv)

    def add_evidence(self, investigation_id: str, item: Any) -> Investigation:
        inv = self.get_investigation(investigation_id)
        if inv is None:
            raise KeyError(investigation_id)
        inv.evidence.append(item)
        return self.update_investigation(inv)

    # ------------------------------------------------------------------
    # audit
    # ------------------------------------------------------------------
    def create_audit(self, event: AuditEvent) -> AuditEvent:
        return self._set("audit_logs", event.audit_id, event)

    def list_audit(
        self,
        limit: int = 200,
        investigation_id: Optional[str] = None,
        transaction_id: Optional[str] = None,
    ) -> list[AuditEvent]:
        docs = self._cols["audit_logs"].order_by("timestamp", direction="DESCENDING").limit(limit + 50).get()
        items = [AuditEvent.model_validate(d.to_dict()) for d in docs]
        result = []
        for event in items:
            if investigation_id and event.investigation_id != investigation_id:
                continue
            if transaction_id and event.transaction_id != transaction_id:
                continue
            result.append(event)
            if len(result) >= limit:
                break
        return result

    # ------------------------------------------------------------------
    # runs
    # ------------------------------------------------------------------
    def create_run(self, run: AgentRun) -> AgentRun:
        return self._set("agent_runs", run.run_id, run)

    def get_run(self, run_id: str) -> Optional[AgentRun]:
        return self._get("agent_runs", run_id)

    def update_run(self, run: AgentRun) -> AgentRun:
        return self._set("agent_runs", run.run_id, run)

    # ------------------------------------------------------------------
    # actions
    # ------------------------------------------------------------------
    def create_action(self, action: Action) -> Action:
        return self._set("actions", action.action_id, action)

    def update_action(self, action: Action) -> Action:
        return self._set("actions", action.action_id, action)

    def list_actions(self, investigation_id: str) -> list[Action]:
        docs = (
            self._cols["actions"].where("investigation_id", "==", investigation_id).get()
        )
        items = [Action.model_validate(d.to_dict()) for d in docs]
        items.sort(key=lambda a: a.created_at)
        return items

    def list_actions_for_transaction(self, transaction_id: str) -> list[Action]:
        docs = self._cols["actions"].where("payload.transaction_id", "==", transaction_id).get()
        items = [Action.model_validate(d.to_dict()) for d in docs]
        items.sort(key=lambda a: a.created_at)
        return items

    # ------------------------------------------------------------------
    # events (dedup)
    # ------------------------------------------------------------------
    def save_event(self, event: StoredEvent) -> StoredEvent:
        return self._set("events", event.event_id, event)

    def get_event(self, event_id: str) -> Optional[StoredEvent]:
        return self._get("events", event_id)

    def list_events(self, limit: int = 100) -> list[StoredEvent]:
        return self._list("events", "received_at", limit, 0)
