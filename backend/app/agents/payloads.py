# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Typed payloads flowing between workflow nodes (and agent schemas).

Each stage declares its input/output as a pydantic model, which ADK uses
for schema validation (``input_schema`` / ``output_schema`` on agents and
parameter binding on function nodes).
"""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class TraceState(BaseModel):
    """Session state seeded when an incident event kicks off a run."""

    investigation_id: str = ""
    incident_id: str = ""
    transaction_id: str = ""
    event_type: str = ""
    event_id: str = ""


class InvestigationContext(BaseModel):
    """What the investigator agent receives (input_schema)."""

    investigation_id: str
    incident_id: str
    transaction_id: str
    event_type: str


class EvidenceDraft(BaseModel):
    """JSON-safe evidence item returned by the LLM (output_schema).

    Deliberately excludes datetimes: ADK parses the model's structured
    response into this schema and re-serializes it with json.dumps, which
    cannot handle datetime objects (``captured_at`` is stamped later on
    persistence).
    """

    step: str
    tool: str
    transaction_id: str
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)


class InvestigationSummary(BaseModel):
    """What the investigator must return (output_schema) after gathering evidence."""

    transaction_id: str
    evidence: list[EvidenceDraft] = Field(default_factory=list)
    tools_used: list[str] = Field(default_factory=list)
    notes: str = ""


class EvidenceCorrelation(BaseModel):
    """Deterministic facts extracted from tool results (analyzer input)."""

    transaction_id: str
    payment_status: str
    ledger_status: str
    settlement_status: str
    settlement_reason: Optional[str] = None
    settlement_retryable: bool = False
    settlement_retry_count: int = 0
    webhook_status: str = "UNKNOWN"
    log_messages: list[str] = Field(default_factory=list)

    def facts(self) -> list[str]:
        out = [
            f"Payment status = {self.payment_status}",
            f"Ledger status = {self.ledger_status}",
            f"Settlement status = {self.settlement_status}",
            f"Settlement reason = {self.settlement_reason or 'N/A'}",
            f"Settlement retryable = {self.settlement_retryable}",
            f"Settlement retry count = {self.settlement_retry_count}",
            f"Webhook status = {self.webhook_status}",
        ]
        out.extend(f"Log: {m}" for m in self.log_messages)
        return out


class RootCauseAnalysis(BaseModel):
    """What the analyzer agent must return (output_schema)."""

    transaction_id: str
    root_cause: str
    root_cause_code: str
    confidence: float
    reasoning: str
    supporting_evidence: list[str] = Field(default_factory=list)


class PolicyEvaluation(BaseModel):
    """Safety policy verdict (deterministic stage)."""

    transaction_id: str
    decision: str
    checks: list[dict[str, Any]] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)


class ExecutionResult(BaseModel):
    """Outcome of the remediation execution stage."""

    transaction_id: str
    status: str  # success | error | blocked
    message: str
    action_id: Optional[str] = None
    idempotency_key: Optional[str] = None


class VerificationResult(BaseModel):
    """Outcome of the post-remediation verification stage."""

    transaction_id: str
    passed: bool
    settlement_status: str
    ledger_status: str
    message: str
