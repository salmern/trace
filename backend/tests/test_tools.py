# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Tests for the ADK function tools: contracts, validation, audit."""

from __future__ import annotations

import pytest

from app.domain.enums import AuditAction, PolicyDecision
from app.tools.tools import build_trace_tools


@pytest.fixture
def tools(container):
    return build_trace_tools(container.tool_factory)


def _call(tool, **kwargs):
    return tool(**kwargs)


def test_all_required_tools_exist(tools):
    names = {t.__name__ for t in tools}
    required = {
        "get_transaction",
        "get_ledger_entry",
        "get_settlement",
        "get_webhook_events",
        "search_logs",
        "get_incident",
        "create_incident",
        "update_incident",
        "retry_settlement",
        "verify_transaction_state",
        "create_investigation_report",
    }
    assert required <= names


def test_get_transaction_success_and_audit(container, tools):
    result = _call(tools[0], transaction_id="TX-847291")
    assert result["status"] == "success"
    assert result["transaction"]["payment_status"] == "SUCCESS"
    codes = {e.action for e in container.store.list_audit()}
    assert AuditAction.TRANSACTION_RETRIEVED.value in codes


def test_invalid_transaction_id_rejected(container, tools):
    result = _call(tools[0], transaction_id="")
    assert result["status"] == "error"
    assert result["error"] == "INVALID_ARGUMENT"
    result = _call(tools[0], transaction_id="bad id with spaces!!")
    assert result["status"] == "error"


def test_not_found_returns_error_not_fake_success(container, tools):
    result = _call(tools[0], transaction_id="TX-MISSING")
    assert result["status"] == "error"
    assert result["error"] == "NOT_FOUND"


def test_ledger_settlement_webhook_logs(container, tools):
    assert _call(tools[1], transaction_id="TX-847291")["status"] == "success"
    s = _call(tools[2], transaction_id="TX-847291")["settlement"]
    assert s["failure_reason"] == "PROVIDER_TIMEOUT"
    assert _call(tools[3], transaction_id="TX-847291")["count"] >= 1
    logs = _call(tools[4], transaction_id="TX-847291", limit=5)
    assert logs["status"] == "success" and logs["count"] >= 1


def test_incident_tools(container, tools):
    created = _call(tools[6], transaction_id="TX-847291", event_type="payment.settlement_failed")
    assert created["status"] == "success"
    inc_id = created["incident"]["incident_id"]
    got = _call(tools[5], incident_id=inc_id)
    assert got["incident"]["incident_id"] == inc_id
    updated = _call(tools[7], incident_id=inc_id, status="RESOLVED")
    assert updated["incident"]["status"] == "RESOLVED"
    bad = _call(tools[7], incident_id=inc_id, status="NOT_A_STATUS")
    assert bad["status"] == "error"


def test_retry_settlement_blocked_without_policy_approval(container, tools):
    # TX-847292 (INSUFFICIENT_FUNDS) is NOT auto-approved by policy
    result = _call(tools[8], transaction_id="TX-847292", idempotency_key="k")
    assert result["status"] == "blocked"
    assert result["decision"] == PolicyDecision.HUMAN_APPROVAL_REQUIRED.value
    # And it must NOT have executed
    settlement = container.simulator.get_settlement("TX-847292")
    assert settlement.status == "FAILED"
    assert settlement.retry_count == 0


def test_retry_settlement_approved_executes_and_records_action(container, tools):
    result = _call(tools[8], transaction_id="TX-847291", idempotency_key="k-123")
    assert result["status"] == "success"
    settlement = container.simulator.get_settlement("TX-847291")
    assert settlement.status == "SUCCESS"
    actions = container.store.list_actions_for_transaction("TX-847291")
    assert len(actions) == 1
    assert actions[0].status == "SUCCEEDED"
    assert actions[0].payload["idempotency_key"] == "k-123"
    codes = {e.action for e in container.store.list_audit()}
    assert AuditAction.REMEDIATION_STARTED.value in codes
    assert AuditAction.REMEDIATION_COMPLETED.value in codes


def test_retry_settlement_no_double_execution_same_key(container, tools):
    first = _call(tools[8], transaction_id="TX-847291", idempotency_key="k-same")
    assert first["status"] == "success"
    # second call: policy now blocks (settlement SUCCESS, key consumed)
    second = _call(tools[8], transaction_id="TX-847291", idempotency_key="k-same")
    assert second["status"] == "blocked"
    assert container.simulator.get_settlement("TX-847291").retry_count == 1


def test_verify_transaction_state_tool(container, tools):
    before = _call(tools[9], transaction_id="TX-847291")
    assert before["consistent"] is False
    _call(tools[8], transaction_id="TX-847291", idempotency_key="k-v")
    after = _call(tools[9], transaction_id="TX-847291")
    assert after["consistent"] is True


def test_create_investigation_report(container, tools):
    from app.domain.enums import InvestigationStatus
    from app.domain.models import Investigation

    inv = Investigation(
        investigation_id="inv-report-1",
        incident_id="inc-1",
        transaction_id="TX-847291",
        status=InvestigationStatus.COMPLETED.value,
        root_cause="Settlement provider timeout",
        confidence=0.95,
    )
    container.store.create_investigation(inv)
    result = _call(tools[10], investigation_id="inv-report-1")
    assert result["status"] == "success"
    assert "Settlement provider timeout" in result["report"]
    stored = container.store.get_investigation("inv-report-1")
    assert stored.report == result["report"]


def test_tool_error_paths_never_fake_success(container, tools):
    # Record lookups for unknown transactions return explicit errors...
    for tool in (tools[0], tools[1], tools[2]):
        result = _call(tool, transaction_id="TX-DOES-NOT-EXIST")
        assert result["status"] == "error"
        assert result["error"] == "NOT_FOUND"
    # ...while log/webhook searches legitimately return empty success (no data).
    for tool in (tools[3], tools[4]):
        result = _call(tool, transaction_id="TX-DOES-NOT-EXIST")
        assert result["status"] == "success"
        assert result["count"] == 0
