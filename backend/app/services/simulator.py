# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Controlled payment operations simulator.

Simulates transactions, ledger entries, settlements, webhook events and
logs - the same shapes a real payment stack would expose. It NEVER moves
real money. Behaviour is behind provider interfaces so real integrations
(e.g. Stripe, Adyen, an internal ledger) can replace the mock later
without touching agent or tool code.

The simulator mutates state; audit/timeline recording is the
responsibility of the tool and workflow layers.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional, Protocol

from app.domain.enums import (
    LedgerStatus,
    PaymentStatus,
    SettlementFailureReason,
    SettlementStatus,
    WebhookStatus,
)
from app.domain.models import (
    LedgerEntry,
    PaymentLog,
    Settlement,
    Transaction,
    WebhookEvent,
)
from app.repositories.base import PaymentDataStore
from app.utils import new_id


# ---------------------------------------------------------------------------
# Provider interfaces (swap for real integrations later)
# ---------------------------------------------------------------------------


@dataclass
class SettlementAttempt:
    success: bool
    reason: Optional[str] = None  # SettlementFailureReason when failed
    message: str = ""


class SettlementProvider(Protocol):
    """Interface of the settlement gateway / provider."""

    def settle(self, transaction: Transaction, idempotency_key: str) -> SettlementAttempt: ...


class MockSettlementProvider:
    """Simulated gateway.

    A provider that previously timed out (PROVIDER_TIMEOUT) is treated as
    recovered and succeeds on retry. Permanent provider-side failures
    (insufficient funds, invalid account) keep failing. ``fail_next_retries``
    lets tests simulate a provider that stays down.
    """

    def __init__(self, fail_next_retries: int = 0) -> None:
        self.fail_next_retries = fail_next_retries

    def settle(self, transaction: Transaction, idempotency_key: str) -> SettlementAttempt:
        if self.fail_next_retries > 0:
            self.fail_next_retries -= 1
            return SettlementAttempt(
                success=False,
                reason=SettlementFailureReason.PROVIDER_TIMEOUT.value,
                message="Settlement provider timed out again",
            )
        return SettlementAttempt(
            success=True,
            message="Settlement completed successfully",
        )


# ---------------------------------------------------------------------------
# Simulator
# ---------------------------------------------------------------------------


class PaymentSimulator:
    def __init__(
        self,
        store: PaymentDataStore,
        provider: Optional[SettlementProvider] = None,
        max_retry_count: int = 3,
    ) -> None:
        self.store = store
        self.provider = provider or MockSettlementProvider()
        self.max_retry_count = max_retry_count

    # -- reads --------------------------------------------------------------

    def get_transaction(self, transaction_id: str) -> Optional[Transaction]:
        return self.store.get_transaction(transaction_id)

    def get_ledger_entry(self, transaction_id: str) -> Optional[LedgerEntry]:
        return self.store.get_ledger_entry(transaction_id)

    def get_settlement(self, transaction_id: str) -> Optional[Settlement]:
        return self.store.get_settlement(transaction_id)

    def get_webhook_events(self, transaction_id: str) -> list[WebhookEvent]:
        return self.store.list_webhook_events(transaction_id)

    def search_logs(
        self,
        transaction_id: str,
        limit: int = 20,
        source: Optional[str] = None,
        level: Optional[str] = None,
    ) -> list[PaymentLog]:
        return self.store.search_logs(transaction_id, limit=limit, source=source, level=level)

    # -- state mutation -------------------------------------------------------

    def record_settlement_failure(
        self,
        transaction_id: str,
        reason: str = SettlementFailureReason.PROVIDER_TIMEOUT.value,
        *,
        retryable: bool = True,
    ) -> Settlement:
        """Simulate the provider failing a settlement (used by seed + demo trigger)."""
        settlement = self.store.get_settlement(transaction_id)
        if settlement is None:
            raise KeyError(f"no settlement for {transaction_id}")
        settlement.status = SettlementStatus.FAILED.value
        settlement.failure_reason = reason
        settlement.retryable = retryable
        settlement.last_attempt_at = datetime.now(timezone.utc)
        settlement.last_error = f"Settlement failed: {reason}"
        self.store.upsert_settlement(settlement)
        self._log(
            transaction_id,
            level="ERROR",
            source="settlement-service",
            message=f"Settlement failed for {transaction_id}: {reason}",
        )
        return settlement

    def retry_settlement(self, transaction_id: str, idempotency_key: str) -> dict:
        """Attempt settlement via the provider. Returns a structured result.

        Hard invariants enforced here (policy gates live in the tool layer):
          * already successful  -> idempotent no-op success
          * not retryable       -> error NOT_RETRYABLE
          * retry count at max  -> error RETRIES_EXHAUSTED
          * idempotency key conflict -> error KEY_CONFLICT
        """
        settlement = self.store.get_settlement(transaction_id)
        if settlement is None:
            return {"status": "error", "error": "NOT_FOUND", "message": f"No settlement for {transaction_id}"}

        if settlement.status == SettlementStatus.SUCCESS.value:
            return {
                "status": "success",
                "already_success": True,
                "message": "Settlement already successful - nothing to do",
                "settlement": settlement,
            }
        if not settlement.retryable:
            return {
                "status": "error",
                "error": "NOT_RETRYABLE",
                "message": f"Settlement for {transaction_id} is not retryable",
            }
        if settlement.retry_count >= self.max_retry_count:
            return {
                "status": "error",
                "error": "RETRIES_EXHAUSTED",
                "message": f"Retry limit ({self.max_retry_count}) reached for {transaction_id}",
            }
        if settlement.idempotency_key and settlement.idempotency_key != idempotency_key:
            return {
                "status": "error",
                "error": "KEY_CONFLICT",
                "message": f"Idempotency key mismatch for {transaction_id}",
            }

        transaction = self.store.get_transaction(transaction_id)
        if transaction is None:
            return {"status": "error", "error": "NOT_FOUND", "message": f"No transaction {transaction_id}"}

        attempt = self.provider.settle(transaction, idempotency_key)
        settlement.retry_count += 1
        settlement.last_attempt_at = datetime.now(timezone.utc)
        settlement.idempotency_key = idempotency_key

        if attempt.success:
            settlement.status = SettlementStatus.SUCCESS.value
            settlement.failure_reason = None
            settlement.last_error = None
            self.store.upsert_settlement(settlement)
            self._log(
                transaction_id,
                level="INFO",
                source="settlement-service",
                message=f"Settlement succeeded for {transaction_id} (retry #{settlement.retry_count})",
            )
            return {
                "status": "success",
                "message": attempt.message,
                "settlement": settlement,
                "retry_count": settlement.retry_count,
            }

        settlement.status = SettlementStatus.FAILED.value
        settlement.failure_reason = attempt.reason or SettlementFailureReason.UNKNOWN.value
        settlement.last_error = attempt.message
        self.store.upsert_settlement(settlement)
        self._log(
            transaction_id,
            level="ERROR",
            source="settlement-service",
            message=f"Settlement retry {settlement.retry_count} failed for {transaction_id}: {attempt.reason}",
        )
        return {
            "status": "error",
            "error": "SETTLEMENT_FAILED",
            "reason": attempt.reason,
            "message": attempt.message,
            "settlement": settlement,
            "retry_count": settlement.retry_count,
        }

    def verify_transaction_state(self, transaction_id: str) -> dict:
        """Verify settlement + ledger consistency; marks ledger CONSISTENT.

        This is the post-remediation verification step: settlement must be
        SUCCESS and the ledger capture must match the transaction amount.
        """
        transaction = self.store.get_transaction(transaction_id)
        ledger = self.store.get_ledger_entry(transaction_id)
        settlement = self.store.get_settlement(transaction_id)
        if transaction is None or ledger is None or settlement is None:
            return {
                "status": "error",
                "error": "NOT_FOUND",
                "message": f"Incomplete records for {transaction_id}",
            }

        amount_matches = abs(ledger.captured_amount - transaction.amount) < 0.01
        settlement_ok = settlement.status == SettlementStatus.SUCCESS.value
        consistent = settlement_ok and amount_matches

        if consistent and ledger.status != LedgerStatus.CONSISTENT.value:
            ledger.status = LedgerStatus.CONSISTENT.value
            ledger.updated_at = datetime.now(timezone.utc)
            self.store.upsert_ledger_entry(ledger)

        return {
            "status": "success",
            "transaction_id": transaction_id,
            "payment_status": transaction.payment_status,
            "settlement_status": settlement.status,
            "ledger_status": ledger.status,
            "amount_matches": amount_matches,
            "consistent": consistent,
            "message": (
                "Settlement successful and ledger consistent"
                if consistent
                else "Settlement or ledger inconsistent"
            ),
        }

    # -- helpers ---------------------------------------------------------------

    def _log(self, transaction_id: str, *, level: str, source: str, message: str) -> None:
        self.store.append_log(
            PaymentLog(
                log_id=new_id("log"),
                transaction_id=transaction_id,
                level=level,
                source=source,
                message=message,
            )
        )


# ---------------------------------------------------------------------------
# Seed data
# ---------------------------------------------------------------------------


def _tx(
    tx_id: str,
    amount: float,
    payment_status: str,
    ledger_status: str,
    settlement_status: str,
    failure_reason: Optional[str] = None,
    retryable: bool = True,
    retry_count: int = 0,
    webhook_status: str = WebhookStatus.DELIVERED.value,
    age_minutes: int = 30,
) -> tuple[Transaction, LedgerEntry, Settlement, WebhookEvent, list[PaymentLog]]:
    now = datetime.now(timezone.utc)
    created = now - timedelta(minutes=age_minutes)
    tx = Transaction(
        transaction_id=tx_id,
        amount=amount,
        currency="USD",
        payment_status=payment_status,
        payment_method="card",
        merchant_id="merchant-001",
        description=f"Demo transaction {tx_id}",
        created_at=created,
        updated_at=now,
    )
    ledger = LedgerEntry(
        transaction_id=tx_id,
        status=ledger_status,
        captured_amount=amount,
        currency="USD",
        updated_at=now,
    )
    settlement = Settlement(
        transaction_id=tx_id,
        status=settlement_status,
        failure_reason=failure_reason,
        retry_count=retry_count,
        retryable=retryable,
        idempotency_key=None,
        provider="mock-gateway",
        last_attempt_at=now if settlement_status == "FAILED" else None,
        last_error=f"Settlement failed: {failure_reason}" if failure_reason else None,
        updated_at=now,
    )
    webhook = WebhookEvent(
        transaction_id=tx_id,
        event_name="payment.captured",
        status=webhook_status,
        attempts=1,
        last_delivered_at=now - timedelta(minutes=25),
    )
    logs = [
        PaymentLog(
            log_id=new_id("log"),
            transaction_id=tx_id,
            timestamp=created + timedelta(seconds=5),
            level="INFO",
            source="payment-service",
            message=f"Payment captured for {tx_id}",
        ),
        PaymentLog(
            log_id=new_id("log"),
            transaction_id=tx_id,
            timestamp=now - timedelta(minutes=20),
            level="INFO",
            source="ledger-service",
            message=f"Ledger entry CAPTURED for {tx_id}",
        ),
        PaymentLog(
            log_id=new_id("log"),
            transaction_id=tx_id,
            timestamp=now - timedelta(minutes=2),
            level="ERROR" if settlement_status == "FAILED" else "INFO",
            source="settlement-service",
            message=(
                f"Settlement failed for {tx_id}: {failure_reason}"
                if failure_reason
                else f"Settlement completed for {tx_id}"
            ),
        ),
    ]
    return tx, ledger, settlement, webhook, logs


def seed_demo_data(simulator: PaymentSimulator) -> None:
    """Seed the demo transactions.

    * TX-847291 - PRIMARY DEMO: settlement FAILED (PROVIDER_TIMEOUT),
      retryable, no retries used -> TRACE retries autonomously -> RESOLVED.
    * TX-847292 - settlement FAILED (INSUFFICIENT_FUNDS), retryable ->
      safety policy requests HUMAN_APPROVAL_REQUIRED.
    * TX-847293 - settlement FAILED (PROVIDER_TIMEOUT) but retries
      exhausted -> policy DENIES autonomous retry.
    * TX-847294 - healthy transaction (settlement SUCCESS, ledger
      CONSISTENT) for the transactions view.
    """
    store = simulator.store
    specs = [
        ("TX-847291", 249.99, PaymentStatus.SUCCESS.value, LedgerStatus.CAPTURED.value,
         SettlementStatus.FAILED.value, SettlementFailureReason.PROVIDER_TIMEOUT.value, True, 0),
        ("TX-847292", 89.00, PaymentStatus.SUCCESS.value, LedgerStatus.CAPTURED.value,
         SettlementStatus.FAILED.value, SettlementFailureReason.INSUFFICIENT_FUNDS.value, True, 0),
        ("TX-847293", 12.50, PaymentStatus.SUCCESS.value, LedgerStatus.CAPTURED.value,
         SettlementStatus.FAILED.value, SettlementFailureReason.PROVIDER_TIMEOUT.value, True, 5),
        ("TX-847294", 499.00, PaymentStatus.SUCCESS.value, LedgerStatus.CONSISTENT.value,
         SettlementStatus.SUCCESS.value, None, True, 1),
    ]
    for spec in specs:
        tx, ledger, settlement, webhook, logs = _tx(*spec)
        store.upsert_transaction(tx)
        store.upsert_ledger_entry(ledger)
        store.upsert_settlement(settlement)
        store.upsert_webhook_event(webhook)
        for log in logs:
            store.append_log(log)
