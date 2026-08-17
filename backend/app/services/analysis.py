# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Evidence correlation and root-cause analysis.

Facts are always gathered by tools. This module provides:

  * ``correlate_evidence`` - deterministic assembly of the evidence facts
    a root-cause decision is based on (never invented by the model).
  * ``derive_root_cause`` - deterministic rules that map the correlated
    facts to a root cause. Used as the offline/scripted baseline and as
    ground truth for tests; when Gemini is available the analyzer agent
    reasons over the same facts (and must cite them).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from app.domain.enums import (
    LedgerStatus,
    PaymentStatus,
    SettlementFailureReason,
    SettlementStatus,
    WebhookStatus,
)


@dataclass
class CorrelatedFacts:
    """Evidence facts; all fields default so missing/None serialized keys
    (e.g. settlement_reason=None) never break offline derivation."""

    transaction_id: str = ""
    payment_status: str = "UNKNOWN"
    ledger_status: str = "UNKNOWN"
    settlement_status: str = "UNKNOWN"
    settlement_reason: Optional[str] = None
    settlement_retryable: bool = False
    settlement_retry_count: int = 0
    webhook_status: str = "UNKNOWN"
    log_messages: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "transaction_id": self.transaction_id,
            "payment_status": self.payment_status,
            "ledger_status": self.ledger_status,
            "settlement_status": self.settlement_status,
            "settlement_reason": self.settlement_reason,
            "settlement_retryable": self.settlement_retryable,
            "settlement_retry_count": self.settlement_retry_count,
            "webhook_status": self.webhook_status,
            "log_messages": self.log_messages,
        }

    def facts(self) -> list[str]:
        """Human-readable evidence lines (what the root cause must cite)."""
        out = [
            f"Payment status = {self.payment_status}",
            f"Ledger status = {self.ledger_status}",
            f"Settlement status = {self.settlement_status}",
            f"Settlement reason = {self.settlement_reason or 'N/A'}",
            f"Settlement retryable = {self.settlement_retryable}",
            f"Settlement retry count = {self.settlement_retry_count}",
            f"Webhook status = {self.webhook_status}",
        ]
        for msg in self.log_messages:
            out.append(f"Log: {msg}")
        return out


@dataclass
class RootCauseResult:
    root_cause: str
    root_cause_code: str
    confidence: float
    reasoning: str
    supporting_evidence: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "root_cause": self.root_cause,
            "root_cause_code": self.root_cause_code,
            "confidence": self.confidence,
            "reasoning": self.reasoning,
            "supporting_evidence": self.supporting_evidence,
        }


def correlate_evidence(
    transaction_id: str,
    payment_status: Optional[str],
    ledger_status: Optional[str],
    settlement_status: Optional[str],
    settlement_reason: Optional[str],
    settlement_retryable: Optional[bool],
    settlement_retry_count: Optional[int],
    webhook_status: Optional[str],
    log_messages: list[str],
) -> CorrelatedFacts:
    """Deterministic assembly of the evidence facts for root-cause analysis."""
    return CorrelatedFacts(
        transaction_id=transaction_id,
        payment_status=payment_status or "UNKNOWN",
        ledger_status=ledger_status or "UNKNOWN",
        settlement_status=settlement_status or "UNKNOWN",
        settlement_reason=settlement_reason,
        settlement_retryable=bool(settlement_retryable),
        settlement_retry_count=settlement_retry_count or 0,
        webhook_status=webhook_status or "UNKNOWN",
        log_messages=list(log_messages),
    )


def derive_root_cause(facts: CorrelatedFacts) -> RootCauseResult:
    """Deterministic rules mapping correlated facts to a root cause.

    These rules mirror what Gemini is asked to conclude from the same
    evidence, so the offline demo and tests are always reproducible.
    """
    evidence = facts.facts()
    reason = facts.settlement_reason

    if facts.settlement_status == SettlementStatus.SUCCESS.value:
        return RootCauseResult(
            root_cause="No active issue - settlement already successful",
            root_cause_code="NO_ISSUE",
            confidence=0.99,
            reasoning="Settlement and ledger are already consistent; nothing to remediate.",
            supporting_evidence=evidence,
        )

    if reason == SettlementFailureReason.PROVIDER_TIMEOUT.value:
        return RootCauseResult(
            root_cause="Settlement provider timeout",
            root_cause_code="PROVIDER_TIMEOUT",
            confidence=0.95,
            reasoning=(
                "Settlement failed with PROVIDER_TIMEOUT while payment was captured "
                "and the ledger is consistent. Logs confirm the provider timed out. "
                "The failure is retryable, so a single retry is expected to succeed."
            ),
            supporting_evidence=evidence,
        )

    if reason == SettlementFailureReason.INSUFFICIENT_FUNDS.value:
        return RootCauseResult(
            root_cause="Insufficient funds at settlement provider",
            root_cause_code="INSUFFICIENT_FUNDS",
            confidence=0.9,
            reasoning=(
                "Settlement failed with INSUFFICIENT_FUNDS. This may resolve once "
                "funds are available; requires human review before retrying."
            ),
            supporting_evidence=evidence,
        )

    if reason in (SettlementFailureReason.INVALID_ACCOUNT.value, SettlementFailureReason.PROVIDER_ERROR.value):
        return RootCauseResult(
            root_cause="Permanent settlement provider error",
            root_cause_code=reason,
            confidence=0.88,
            reasoning="The settlement provider reported a permanent error; retrying is unlikely to help.",
            supporting_evidence=evidence,
        )

    return RootCauseResult(
        root_cause=f"Settlement failure ({facts.settlement_reason or 'UNKNOWN'})",
        root_cause_code=reason or "UNKNOWN",
        confidence=0.7,
        reasoning="Settlement failed without a clearly recoverable signal; further review recommended.",
        supporting_evidence=evidence,
    )
