# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Remediation safety policy.

TRACE never blindly executes financial actions. Every remediation is
gated by a deterministic, code-based policy - the model is never asked
to decide whether an action is safe. The policy is evaluated against
facts gathered by tools and recorded as audit evidence.

Decision rules:
  * APPROVED                - every gate passes (autonomous execution)
  * HUMAN_APPROVAL_REQUIRED - a gate failed but the situation is
    recoverable by a human (e.g. funds may arrive, provider may recover)
  * DENIED                  - a permanent gate failed (non-retryable,
    retries exhausted, payment not successful) - no point approving

Gates (all required for APPROVED):
  1. payment status is SUCCESS
  2. ledger status is CAPTURED
  3. settlement status is FAILED
  4. settlement is retryable
  5. retry count below configured maximum
  6. failure reason is auto-retryable (transient, e.g. PROVIDER_TIMEOUT)
  7. a fresh idempotency key is available (no key conflict)
  8. no previous successful remediation exists for this transaction
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from app.domain.enums import (
    ActionStatus,
    ActionType,
    LedgerStatus,
    PaymentStatus,
    PolicyDecision,
    SettlementStatus,
)
from app.domain.models import LedgerEntry, Settlement, Transaction
from app.repositories.base import TraceStore


@dataclass
class PolicyCheck:
    name: str
    passed: bool
    detail: str
    permanent: bool = False


@dataclass
class PolicyResult:
    decision: str
    checks: list[PolicyCheck] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)

    @property
    def approved(self) -> bool:
        return self.decision == PolicyDecision.APPROVED.value


class SafetyPolicy:
    def __init__(self, store: TraceStore, max_retry_count: int = 3) -> None:
        self._store = store
        self.max_retry_count = max_retry_count

    def evaluate(
        self,
        transaction: Optional[Transaction],
        ledger: Optional[LedgerEntry],
        settlement: Optional[Settlement],
    ) -> PolicyResult:
        checks: list[PolicyCheck] = []
        reasons: list[str] = []

        tx_status = transaction.payment_status if transaction else None
        ledger_status = ledger.status if ledger else None
        settlement_status = settlement.status if settlement else None
        retryable = settlement.retryable if settlement else False
        retry_count = settlement.retry_count if settlement else 0

        # 1. payment must have succeeded
        payment_ok = tx_status == PaymentStatus.SUCCESS.value
        checks.append(
            PolicyCheck(
                "payment_success",
                payment_ok,
                f"Payment status is {tx_status}",
                permanent=not payment_ok,
            )
        )

        # 2. ledger must have captured the funds
        ledger_ok = ledger_status == LedgerStatus.CAPTURED.value
        checks.append(
            PolicyCheck(
                "ledger_captured",
                ledger_ok,
                f"Ledger status is {ledger_status}",
                permanent=not ledger_ok,
            )
        )

        # 3. settlement must be in failed state
        settlement_failed = settlement_status == SettlementStatus.FAILED.value
        checks.append(
            PolicyCheck(
                "settlement_failed",
                settlement_failed,
                f"Settlement status is {settlement_status}",
                permanent=not settlement_failed,
            )
        )

        # 4. settlement must be retryable
        checks.append(
            PolicyCheck(
                "settlement_retryable",
                retryable,
                f"Settlement retryable is {retryable}",
                permanent=not retryable,
            )
        )

        # 5. retry count below maximum
        retries_ok = retry_count < self.max_retry_count
        checks.append(
            PolicyCheck(
                "retry_count_below_max",
                retries_ok,
                f"Retry count {retry_count} < max {self.max_retry_count}",
                permanent=not retries_ok,
            )
        )

        # 6. failure reason is auto-retryable (transient infra errors only)
        reason = settlement.failure_reason if settlement else None
        auto_retryable = reason in ("PROVIDER_TIMEOUT", "NETWORK_ERROR")
        checks.append(
            PolicyCheck(
                "failure_reason_auto_retryable",
                auto_retryable,
                f"Settlement failure reason {reason} is auto-retryable",
            )
        )

        # 7. idempotency key available (no consumed key on record)
        key_available = not settlement.idempotency_key if settlement else False
        checks.append(
            PolicyCheck(
                "idempotency_key_available",
                key_available,
                "No idempotency key conflict on settlement record",
            )
        )

        # 8. no previous successful remediation for this transaction
        prior = self._prior_successful_remediation(transaction.transaction_id if transaction else "")
        no_prior = not prior
        checks.append(
            PolicyCheck(
                "no_prior_remediation",
                no_prior,
                f"Prior successful remediation exists: {prior}" if prior else "No prior successful remediation",
                permanent=bool(prior),
            )
        )

        failed = [c for c in checks if not c.passed]
        if not failed:
            decision = PolicyDecision.APPROVED.value
            reasons.append("All safety gates passed - autonomous remediation permitted")
        elif any(c.permanent for c in failed):
            decision = PolicyDecision.DENIED.value
            reasons.append(
                "Permanent safety gate failed: "
                + ", ".join(c.name for c in failed if c.permanent)
            )
        else:
            decision = PolicyDecision.HUMAN_APPROVAL_REQUIRED.value
            reasons.append(
                "Transient safety gate failed - human approval required: "
                + ", ".join(c.name for c in failed)
            )

        return PolicyResult(decision=decision, checks=checks, reasons=reasons)

    def _prior_successful_remediation(self, transaction_id: str) -> Optional[dict]:
        if not transaction_id:
            return None
        for action in self._store.list_actions_for_transaction(transaction_id):
            if (
                action.action_type == ActionType.SETTLEMENT_RETRY.value
                and action.status == ActionStatus.SUCCEEDED.value
            ):
                return action.model_dump(mode="json")
        return None
