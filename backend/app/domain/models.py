# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Pydantic domain models.

These are the single source of truth for the data shapes used by the
simulator, repositories, tools, the agent workflow, the API and the
dashboard. ``extra="allow"`` keeps Firestore round-trips lossless.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DomainModel(BaseModel):
    model_config = ConfigDict(extra="allow")


# ---------------------------------------------------------------------------
# Payment simulator domain
# ---------------------------------------------------------------------------


class Transaction(DomainModel):
    transaction_id: str
    amount: float
    currency: str = "USD"
    payment_status: str = "PENDING"
    payment_method: str = "card"
    merchant_id: str = "merchant-001"
    description: str = ""
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class LedgerEntry(DomainModel):
    transaction_id: str
    status: str = "PENDING"
    captured_amount: float = 0.0
    currency: str = "USD"
    updated_at: datetime = Field(default_factory=utcnow)


class Settlement(DomainModel):
    transaction_id: str
    status: str = "PENDING"
    failure_reason: Optional[str] = None
    retry_count: int = 0
    retryable: bool = True
    idempotency_key: Optional[str] = None
    provider: str = "mock-gateway"
    last_attempt_at: Optional[datetime] = None
    last_error: Optional[str] = None
    updated_at: datetime = Field(default_factory=utcnow)


class WebhookEvent(DomainModel):
    transaction_id: str
    event_name: str
    status: str = "PENDING"
    attempts: int = 0
    last_delivered_at: Optional[datetime] = None
    last_error: Optional[str] = None


class PaymentLog(DomainModel):
    log_id: str
    transaction_id: str
    timestamp: datetime = Field(default_factory=utcnow)
    level: str = "INFO"
    source: str = "settlement-service"
    message: str = ""


# ---------------------------------------------------------------------------
# Operations domain (incidents, investigations, audit)
# ---------------------------------------------------------------------------


class PaymentEvent(DomainModel):
    """Inbound event payload (Pub/Sub message body)."""

    event_id: str
    event_type: str
    transaction_id: str
    timestamp: datetime = Field(default_factory=utcnow)
    source: str = "payment-simulator"
    payload: dict[str, Any] = Field(default_factory=dict)


class Incident(DomainModel):
    incident_id: str
    event_id: str
    event_type: str
    transaction_id: str
    status: str = "OPEN"
    failure_reason: Optional[str] = None
    investigation_id: Optional[str] = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    resolved_at: Optional[datetime] = None


class TimelineEntry(DomainModel):
    timestamp: datetime = Field(default_factory=utcnow)
    code: str = ""
    message: str = ""
    detail: dict[str, Any] = Field(default_factory=dict)


class EvidenceItem(DomainModel):
    step: str
    tool: str
    transaction_id: str
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)
    captured_at: datetime = Field(default_factory=utcnow)


class Investigation(DomainModel):
    investigation_id: str
    incident_id: str
    transaction_id: str
    status: str = "RUNNING"
    trigger: dict[str, Any] = Field(default_factory=dict)
    started_at: datetime = Field(default_factory=utcnow)
    completed_at: Optional[datetime] = None
    timeline: list[TimelineEntry] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    root_cause: Optional[str] = None
    root_cause_code: Optional[str] = None
    confidence: Optional[float] = None
    reasoning: Optional[str] = None
    supporting_evidence: list[str] = Field(default_factory=list)
    recommended_action: str = "NONE"
    policy_decision: Optional[str] = None
    executed_action: Optional[dict[str, Any]] = None
    verification: dict[str, Any] = Field(default_factory=dict)
    final_status: Optional[str] = None
    report: Optional[str] = None
    error: Optional[str] = None


class AuditEvent(DomainModel):
    audit_id: str
    timestamp: datetime = Field(default_factory=utcnow)
    actor: str = "trace"
    action: str
    resource_type: str = ""
    resource_id: str = ""
    investigation_id: Optional[str] = None
    transaction_id: Optional[str] = None
    run_id: Optional[str] = None
    detail: dict[str, Any] = Field(default_factory=dict)


class AgentRun(DomainModel):
    run_id: str
    investigation_id: str
    started_at: datetime = Field(default_factory=utcnow)
    finished_at: Optional[datetime] = None
    status: str = "RUNNING"
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    events_count: int = 0
    error: Optional[str] = None


class Action(DomainModel):
    action_id: str
    investigation_id: str
    transaction_id: str
    action_type: str
    status: str = "PENDING"
    idempotency_key: Optional[str] = None
    payload: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utcnow)
    completed_at: Optional[datetime] = None
    error: Optional[str] = None


class StoredEvent(DomainModel):
    """Deduplication record for inbound events (keyed by event_id)."""

    event_id: str
    event_type: str
    transaction_id: str
    received_at: datetime = Field(default_factory=utcnow)
    processed: bool = False
    investigation_id: Optional[str] = None
