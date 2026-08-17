# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Persistence interfaces for TRACE.

``PaymentDataStore`` holds simulator-owned state (transactions, ledger,
settlements, webhooks, logs). ``TraceStore`` holds operations state
(incidents, investigations, audit, runs, actions, events).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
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


class NotFoundError(Exception):
    """Raised when a requested record does not exist."""

    def __init__(self, resource: str, key: str) -> None:
        super().__init__(f"{resource} not found: {key}")
        self.resource = resource
        self.key = key


# ---------------------------------------------------------------------------
# Payment simulator state
# ---------------------------------------------------------------------------


class PaymentDataStore(ABC):
    @abstractmethod
    def get_transaction(self, transaction_id: str) -> Optional[Transaction]: ...

    @abstractmethod
    def list_transactions(self, limit: int = 100, offset: int = 0) -> list[Transaction]: ...

    @abstractmethod
    def upsert_transaction(self, tx: Transaction) -> Transaction: ...

    @abstractmethod
    def get_ledger_entry(self, transaction_id: str) -> Optional[LedgerEntry]: ...

    @abstractmethod
    def upsert_ledger_entry(self, entry: LedgerEntry) -> LedgerEntry: ...

    @abstractmethod
    def get_settlement(self, transaction_id: str) -> Optional[Settlement]: ...

    @abstractmethod
    def upsert_settlement(self, settlement: Settlement) -> Settlement: ...

    @abstractmethod
    def list_webhook_events(self, transaction_id: str) -> list[WebhookEvent]: ...

    @abstractmethod
    def upsert_webhook_event(self, event: WebhookEvent) -> WebhookEvent: ...

    @abstractmethod
    def search_logs(
        self,
        transaction_id: str,
        limit: int = 50,
        source: Optional[str] = None,
        level: Optional[str] = None,
        since: Optional[datetime] = None,
    ) -> list[PaymentLog]: ...

    @abstractmethod
    def append_log(self, log: PaymentLog) -> PaymentLog: ...


# ---------------------------------------------------------------------------
# Operations state
# ---------------------------------------------------------------------------


class TraceStore(ABC):
    # -- incidents ----------------------------------------------------------
    @abstractmethod
    def create_incident(self, incident: Incident) -> Incident: ...

    @abstractmethod
    def get_incident(self, incident_id: str) -> Optional[Incident]: ...

    @abstractmethod
    def update_incident(self, incident: Incident) -> Incident: ...

    @abstractmethod
    def list_incidents(self, limit: int = 100, offset: int = 0, status: Optional[str] = None) -> list[Incident]: ...

    @abstractmethod
    def find_open_incident(self, transaction_id: str, event_type: str) -> Optional[Incident]: ...

    # -- investigations -----------------------------------------------------
    @abstractmethod
    def create_investigation(self, inv: Investigation) -> Investigation: ...

    @abstractmethod
    def get_investigation(self, investigation_id: str) -> Optional[Investigation]: ...

    @abstractmethod
    def update_investigation(self, inv: Investigation) -> Investigation: ...

    @abstractmethod
    def list_investigations(self, limit: int = 100, offset: int = 0, status: Optional[str] = None) -> list[Investigation]: ...

    @abstractmethod
    def append_timeline(
        self,
        investigation_id: str,
        code: str,
        message: str,
        detail: Optional[dict[str, Any]] = None,
    ) -> Investigation: ...

    @abstractmethod
    def add_evidence(self, investigation_id: str, item: Any) -> Investigation: ...

    # -- audit --------------------------------------------------------------
    @abstractmethod
    def create_audit(self, event: AuditEvent) -> AuditEvent: ...

    @abstractmethod
    def list_audit(self, limit: int = 200, investigation_id: Optional[str] = None, transaction_id: Optional[str] = None) -> list[AuditEvent]: ...

    # -- runs ---------------------------------------------------------------
    @abstractmethod
    def create_run(self, run: AgentRun) -> AgentRun: ...

    @abstractmethod
    def get_run(self, run_id: str) -> Optional[AgentRun]: ...

    @abstractmethod
    def update_run(self, run: AgentRun) -> AgentRun: ...

    # -- actions ------------------------------------------------------------
    @abstractmethod
    def create_action(self, action: Action) -> Action: ...

    @abstractmethod
    def update_action(self, action: Action) -> Action: ...

    @abstractmethod
    def list_actions(self, investigation_id: str) -> list[Action]: ...

    @abstractmethod
    def list_actions_for_transaction(self, transaction_id: str) -> list[Action]: ...

    # -- events (dedup) -----------------------------------------------------
    @abstractmethod
    def save_event(self, event: StoredEvent) -> StoredEvent: ...

    @abstractmethod
    def get_event(self, event_id: str) -> Optional[StoredEvent]: ...

    @abstractmethod
    def list_events(self, limit: int = 100) -> list[StoredEvent]: ...
