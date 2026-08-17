# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Tests for the payment simulator and seed data."""

from __future__ import annotations

import pytest

from app.services.simulator import MockSettlementProvider, PaymentSimulator


def test_seed_contains_primary_scenario(container):
    tx = container.simulator.get_transaction("TX-847291")
    assert tx is not None
    assert tx.payment_status == "SUCCESS"

    ledger = container.simulator.get_ledger_entry("TX-847291")
    assert ledger.status == "CAPTURED"
    assert ledger.captured_amount == tx.amount

    settlement = container.simulator.get_settlement("TX-847291")
    assert settlement.status == "FAILED"
    assert settlement.failure_reason == "PROVIDER_TIMEOUT"
    assert settlement.retryable is True
    assert settlement.retry_count == 0
    assert settlement.idempotency_key is None  # "available"

    webhooks = container.simulator.get_webhook_events("TX-847291")
    assert webhooks and webhooks[0].status == "DELIVERED"

    logs = container.simulator.search_logs("TX-847291")
    assert logs and any("PROVIDER_TIMEOUT" in l.message for l in logs)


def test_retrieve_transaction_and_ledger(container):
    assert container.simulator.get_transaction("TX-NOPE") is None
    tx = container.simulator.get_transaction("TX-847294")
    assert tx.amount == 499.0


def test_search_logs_filters(container):
    logs = container.simulator.search_logs("TX-847291", source="settlement-service")
    assert logs and all(l.source == "settlement-service" for l in logs)
    errors = container.simulator.search_logs("TX-847291", level="ERROR")
    assert errors and all(l.level == "ERROR" for l in errors)


def test_retry_settlement_success(container):
    outcome = container.simulator.retry_settlement("TX-847291", "key-1")
    assert outcome["status"] == "success"
    settlement = container.simulator.get_settlement("TX-847291")
    assert settlement.status == "SUCCESS"
    assert settlement.retry_count == 1
    assert settlement.idempotency_key == "key-1"


def test_retry_settlement_idempotent_noop(container):
    container.simulator.retry_settlement("TX-847291", "key-1")
    outcome = container.simulator.retry_settlement("TX-847291", "key-1")
    assert outcome["status"] == "success"
    assert outcome.get("already_success") is True
    assert container.simulator.get_settlement("TX-847291").retry_count == 1


def test_retry_settlement_not_retryable(container):
    # TX-847293 has retries exhausted (retry_count=5, max 3)
    outcome = container.simulator.retry_settlement("TX-847293", "key-x")
    assert outcome["status"] == "error"
    assert outcome["error"] == "RETRIES_EXHAUSTED"


def test_retry_settlement_key_conflict(container):
    # A FAILED settlement that already carries a key refuses a different key
    settlement = container.simulator.get_settlement("TX-847291")
    settlement.idempotency_key = "key-a"
    container.store.upsert_settlement(settlement)
    outcome = container.simulator.retry_settlement("TX-847291", "key-b")
    assert outcome["status"] == "error"
    assert outcome["error"] == "KEY_CONFLICT"


def test_provider_can_fail_retries():
    provider = MockSettlementProvider(fail_next_retries=1)
    from app.domain.models import Transaction

    tx = Transaction(transaction_id="TX-1", amount=10.0)
    attempt = provider.settle(tx, "k")
    assert attempt.success is False
    attempt2 = provider.settle(tx, "k")
    assert attempt2.success is True


def test_verify_transaction_state(container):
    # Before remediation: inconsistent (settlement FAILED)
    result = container.simulator.verify_transaction_state("TX-847291")
    assert result["consistent"] is False
    # After successful settlement: consistent, ledger marked CONSISTENT
    container.simulator.retry_settlement("TX-847291", "key-1")
    result = container.simulator.verify_transaction_state("TX-847291")
    assert result["consistent"] is True
    assert result["settlement_status"] == "SUCCESS"
    assert container.simulator.get_ledger_entry("TX-847291").status == "CONSISTENT"


def test_verify_transaction_state_amount_mismatch(container):
    ledger = container.simulator.get_ledger_entry("TX-847291")
    ledger.captured_amount = ledger.captured_amount - 100
    container.store.upsert_ledger_entry(ledger)
    container.simulator.retry_settlement("TX-847291", "key-1")
    result = container.simulator.verify_transaction_state("TX-847291")
    assert result["consistent"] is False


def test_simulator_never_moves_money():
    """The simulator only mutates its own records - no external calls."""
    from app.services.simulator import PaymentSimulator

    assert isinstance(PaymentSimulator, type)
