# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""In-memory implementation of the repository interfaces.

Used by tests and local development. A simple dict-backed store with
list-based ordering (most recent first). Not durable across restarts -
use ``FirestoreStore`` for deployment.
"""

from __future__ import annotations

import threading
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


class InMemoryStore(PaymentDataStore, TraceStore):
    """One class implementing both interfaces over plain dicts."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.transactions: dict[str, Transaction] = {}
        self.ledger: dict[str, LedgerEntry] = {}
        self.settlements: dict[str, Settlement] = {}
        self.webhooks: dict[str, list[WebhookEvent]] = {}
        self.logs: dict[str, list[PaymentLog]] = {}
        self.incidents: dict[str, Incident] = {}
        self.investigations: dict[str, Investigation] = {}
        self.audit: list[AuditEvent] = []
        self.runs: dict[str, AgentRun] = {}
        self.actions: dict[str, Action] = {}
        self.events: dict[str, StoredEvent] = {}

    # -- payment data --------------------------------------------------------

    def get_transaction(self, transaction_id: str) -> Optional[Transaction]:
        with self._lock:
            return self.transactions.get(transaction_id)

    def list_transactions(self, limit: int = 100, offset: int = 0) -> list[Transaction]:
        with self._lock:
            items = sorted(self.transactions.values(), key=lambda t: t.created_at, reverse=True)
            return items[offset : offset + limit]

    def upsert_transaction(self, tx: Transaction) -> Transaction:
        with self._lock:
            self.transactions[tx.transaction_id] = tx
            return tx

    def get_ledger_entry(self, transaction_id: str) -> Optional[LedgerEntry]:
        with self._lock:
            return self.ledger.get(transaction_id)

    def upsert_ledger_entry(self, entry: LedgerEntry) -> LedgerEntry:
        with self._lock:
            self.ledger[entry.transaction_id] = entry
            return entry

    def get_settlement(self, transaction_id: str) -> Optional[Settlement]:
        with self._lock:
            return self.settlements.get(transaction_id)

    def upsert_settlement(self, settlement: Settlement) -> Settlement:
        with self._lock:
            self.settlements[settlement.transaction_id] = settlement
            return settlement

    def list_webhook_events(self, transaction_id: str) -> list[WebhookEvent]:
        with self._lock:
            return list(self.webhooks.get(transaction_id, []))

    def upsert_webhook_event(self, event: WebhookEvent) -> WebhookEvent:
        with self._lock:
            self.webhooks.setdefault(event.transaction_id, [])
            for i, existing in enumerate(self.webhooks[event.transaction_id]):
                if existing.event_name == event.event_name:
                    self.webhooks[event.transaction_id][i] = event
                    return event
            self.webhooks[event.transaction_id].append(event)
            return event

    def search_logs(
        self,
        transaction_id: str,
        limit: int = 50,
        source: Optional[str] = None,
        level: Optional[str] = None,
        since: Optional[datetime] = None,
    ) -> list[PaymentLog]:
        with self._lock:
            items = list(self.logs.get(transaction_id, []))
        items.sort(key=lambda l: l.timestamp, reverse=True)
        result = []
        for log in items:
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
        with self._lock:
            self.logs.setdefault(log.transaction_id, []).append(log)
            return log

    # -- incidents ------------------------------------------------------------

    def create_incident(self, incident: Incident) -> Incident:
        with self._lock:
            self.incidents[incident.incident_id] = incident
            return incident

    def get_incident(self, incident_id: str) -> Optional[Incident]:
        with self._lock:
            return self.incidents.get(incident_id)

    def update_incident(self, incident: Incident) -> Incident:
        with self._lock:
            incident.updated_at = datetime.now(timezone.utc)
            self.incidents[incident.incident_id] = incident
            return incident

    def list_incidents(self, limit: int = 100, offset: int = 0, status: Optional[str] = None) -> list[Incident]:
        with self._lock:
            items = sorted(self.incidents.values(), key=lambda i: i.created_at, reverse=True)
        if status:
            items = [i for i in items if i.status == status]
        return items[offset : offset + limit]

    def find_open_incident(self, transaction_id: str, event_type: str) -> Optional[Incident]:
        with self._lock:
            for inc in self.incidents.values():
                if (
                    inc.transaction_id == transaction_id
                    and inc.event_type == event_type
                    and inc.status in ("OPEN", "INVESTIGATING", "AWAITING_APPROVAL", "REMEDIATING")
                ):
                    return inc
        return None

    # -- investigations ---------------------------------------------------------

    def create_investigation(self, inv: Investigation) -> Investigation:
        with self._lock:
            self.investigations[inv.investigation_id] = inv
            return inv

    def get_investigation(self, investigation_id: str) -> Optional[Investigation]:
        with self._lock:
            return self.investigations.get(investigation_id)

    def update_investigation(self, inv: Investigation) -> Investigation:
        with self._lock:
            self.investigations[inv.investigation_id] = inv
            return inv

    def list_investigations(self, limit: int = 100, offset: int = 0, status: Optional[str] = None) -> list[Investigation]:
        with self._lock:
            items = sorted(self.investigations.values(), key=lambda i: i.started_at, reverse=True)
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
        with self._lock:
            inv = self.investigations.get(investigation_id)
            if inv is None:
                raise KeyError(investigation_id)
            inv.timeline.append(TimelineEntry(code=code, message=message, detail=detail or {}))
            return inv

    def add_evidence(self, investigation_id: str, item: Any) -> Investigation:
        with self._lock:
            inv = self.investigations.get(investigation_id)
            if inv is None:
                raise KeyError(investigation_id)
            inv.evidence.append(item)
            return inv

    # -- audit -------------------------------------------------------------------

    def create_audit(self, event: AuditEvent) -> AuditEvent:
        with self._lock:
            self.audit.append(event)
            return event

    def list_audit(
        self,
        limit: int = 200,
        investigation_id: Optional[str] = None,
        transaction_id: Optional[str] = None,
    ) -> list[AuditEvent]:
        with self._lock:
            items = list(self.audit)
        items.sort(key=lambda e: e.timestamp, reverse=True)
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

    # -- runs ----------------------------------------------------------------------

    def create_run(self, run: AgentRun) -> AgentRun:
        with self._lock:
            self.runs[run.run_id] = run
            return run

    def get_run(self, run_id: str) -> Optional[AgentRun]:
        with self._lock:
            return self.runs.get(run_id)

    def update_run(self, run: AgentRun) -> AgentRun:
        with self._lock:
            self.runs[run.run_id] = run
            return run

    # -- actions ---------------------------------------------------------------------

    def create_action(self, action: Action) -> Action:
        with self._lock:
            self.actions[action.action_id] = action
            return action

    def update_action(self, action: Action) -> Action:
        with self._lock:
            self.actions[action.action_id] = action
            return action

    def list_actions(self, investigation_id: str) -> list[Action]:
        with self._lock:
            return [
                a
                for a in sorted(self.actions.values(), key=lambda a: a.created_at)
                if a.investigation_id == investigation_id
            ]

    def list_actions_for_transaction(self, transaction_id: str) -> list[Action]:
        with self._lock:
            return [
                a
                for a in sorted(self.actions.values(), key=lambda a: a.created_at)
                if a.payload.get("transaction_id") == transaction_id
            ]

    # -- events ------------------------------------------------------------------------

    def save_event(self, event: StoredEvent) -> StoredEvent:
        with self._lock:
            self.events[event.event_id] = event
            return event

    def get_event(self, event_id: str) -> Optional[StoredEvent]:
        with self._lock:
            return self.events.get(event_id)

    def list_events(self, limit: int = 100) -> list[StoredEvent]:
        with self._lock:
            items = sorted(self.events.values(), key=lambda e: e.received_at, reverse=True)
            return items[:limit]
