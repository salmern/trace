# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Tests for the deterministic remediation safety policy."""

from __future__ import annotations

import pytest

from app.domain.enums import PolicyDecision
from app.domain.models import LedgerEntry, Settlement, Transaction


def _policy(container):
    return container.policy


def _approved_case(container) -> tuple[Transaction, LedgerEntry, Settlement]:
    tx = Transaction(transaction_id="TX-X", amount=10.0, payment_status="SUCCESS")
    ledger = LedgerEntry(transaction_id="TX-X", status="CAPTURED", captured_amount=10.0)
    settlement = Settlement(
        transaction_id="TX-X",
        status="FAILED",
        failure_reason="PROVIDER_TIMEOUT",
        retryable=True,
        retry_count=0,
        idempotency_key=None,
    )
    container.store.upsert_transaction(tx)
    container.store.upsert_ledger_entry(ledger)
    container.store.upsert_settlement(settlement)
    return tx, ledger, settlement


def test_approved_when_all_gates_pass(container):
    tx, ledger, settlement = _approved_case(container)
    result = _policy(container).evaluate(tx, ledger, settlement)
    assert result.decision == PolicyDecision.APPROVED.value
    assert all(c.passed for c in result.checks)


@pytest.mark.parametrize(
    "mutate, expected",
    [
        (lambda tx, ledger, s: setattr(tx, "payment_status", "FAILED"), PolicyDecision.DENIED.value),
        (lambda tx, ledger, s: setattr(ledger, "status", "PENDING"), PolicyDecision.DENIED.value),
        (lambda tx, ledger, s: setattr(s, "status", "PENDING"), PolicyDecision.DENIED.value),
        (lambda tx, ledger, s: setattr(s, "retryable", False), PolicyDecision.DENIED.value),
        (lambda tx, ledger, s: setattr(s, "retry_count", 3), PolicyDecision.DENIED.value),
        (lambda tx, ledger, s: setattr(s, "failure_reason", "INSUFFICIENT_FUNDS"), PolicyDecision.HUMAN_APPROVAL_REQUIRED.value),
        (lambda tx, ledger, s: setattr(s, "failure_reason", None), PolicyDecision.HUMAN_APPROVAL_REQUIRED.value),
        (lambda tx, ledger, s: setattr(s, "idempotency_key", "used-key"), PolicyDecision.HUMAN_APPROVAL_REQUIRED.value),
    ],
)
def test_gate_failures(container, mutate, expected):
    tx, ledger, settlement = _approved_case(container)
    mutate(tx, ledger, settlement)
    result = _policy(container).evaluate(tx, ledger, settlement)
    assert result.decision == expected
    assert any(not c.passed for c in result.checks)


def test_prior_successful_remediation_blocks(container):
    tx, ledger, settlement = _approved_case(container)
    from app.domain.enums import ActionStatus, ActionType
    from app.domain.models import Action

    container.store.create_action(
        Action(
            action_id="act-1",
            investigation_id="inv-1",
            transaction_id="TX-X",
            action_type=ActionType.SETTLEMENT_RETRY.value,
            status=ActionStatus.SUCCEEDED.value,
            payload={"transaction_id": "TX-X"},
        )
    )
    result = _policy(container).evaluate(tx, ledger, settlement)
    assert result.decision == PolicyDecision.DENIED.value
    assert any(c.name == "no_prior_remediation" and not c.passed for c in result.checks)


def test_missing_records_deny(container):
    result = _policy(container).evaluate(None, None, None)
    assert result.decision == PolicyDecision.DENIED.value


def test_seed_scenarios_map_to_expected_decisions(container):
    tx = container.simulator.get_transaction("TX-847291")
    ledger = container.simulator.get_ledger_entry("TX-847291")
    settlement = container.simulator.get_settlement("TX-847291")
    result = _policy(container).evaluate(tx, ledger, settlement)
    assert result.decision == PolicyDecision.APPROVED.value

    s2 = container.simulator.get_settlement("TX-847292")
    result = _policy(container).evaluate(tx, container.simulator.get_ledger_entry("TX-847292"), s2)
    assert result.decision == PolicyDecision.HUMAN_APPROVAL_REQUIRED.value

    s3 = container.simulator.get_settlement("TX-847293")
    result = _policy(container).evaluate(tx, container.simulator.get_ledger_entry("TX-847293"), s3)
    assert result.decision == PolicyDecision.DENIED.value
