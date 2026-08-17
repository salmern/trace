# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""End-to-end tests of the autonomous workflow (the hackathon demo).

payment.settlement_failed -> TRACE -> investigate -> root cause ->
safe retry -> verification -> resolved
"""

from __future__ import annotations

import pytest

from app.config import Settings
from app.container import Container
from app.domain.enums import IncidentStatus, InvestigationStatus
from app.domain.models import PaymentEvent
from app.services.simulator import MockSettlementProvider

from conftest import make_settings


def _event(tx_id: str, event_id: str = "evt-e2e") -> PaymentEvent:
    return PaymentEvent(
        event_id=event_id,
        event_type="payment.settlement_failed",
        transaction_id=tx_id,
        source="payment-simulator",
    )


async def _run(container, event: PaymentEvent):
    result = await container.event_handler.handle(event)
    inv = container.store.get_investigation(result.investigation_id)
    incident = container.store.get_incident(result.incident_id)
    return result, inv, incident


@pytest.mark.asyncio
async def test_primary_scenario_full_pipeline(container):
    result, inv, incident = await _run(container, _event("TX-847291", "evt-e2e-1"))
    assert result.status == "processed"

    # investigation outcome
    assert inv.final_status == "RESOLVED"
    assert inv.status == InvestigationStatus.COMPLETED.value
    assert inv.root_cause == "Settlement provider timeout"
    assert inv.root_cause_code == "PROVIDER_TIMEOUT"
    assert inv.confidence >= 0.9
    assert inv.policy_decision == "APPROVED"
    assert inv.recommended_action == "SETTLEMENT_RETRY"
    assert inv.executed_action and inv.executed_action["action_type"] == "SETTLEMENT_RETRY"

    # evidence came from real tool calls, in order
    assert [e.tool for e in inv.evidence] == [
        "get_transaction",
        "get_ledger_entry",
        "get_settlement",
        "get_webhook_events",
        "search_logs",
    ]

    # final state
    settlement = container.simulator.get_settlement("TX-847291")
    assert settlement.status == "SUCCESS"
    assert settlement.retry_count == 1
    assert settlement.idempotency_key  # stable, event-derived
    assert container.simulator.get_ledger_entry("TX-847291").status == "CONSISTENT"
    assert incident.status == IncidentStatus.RESOLVED.value
    assert incident.resolved_at is not None

    # timeline covers every stage
    codes = [t.code for t in inv.timeline]
    for expected in [
        "INVESTIGATION_STARTED",
        "TRANSACTION_RETRIEVED",
        "LEDGER_CHECKED",
        "SETTLEMENT_CHECKED",
        "WEBHOOK_CHECKED",
        "LOGS_ANALYZED",
        "EVIDENCE_CORRELATED",
        "ROOT_CAUSE_IDENTIFIED",
        "SAFETY_POLICY_EVALUATED",
        "REMEDIATION_STARTED",
        "REMEDIATION_COMPLETED",
        "VERIFICATION_COMPLETED",
        "INCIDENT_RESOLVED",
        "INVESTIGATION_COMPLETED",
    ]:
        assert expected in codes, f"missing timeline step {expected}"

    # report generated
    assert inv.report and "Settlement provider timeout" in inv.report

    # agent run recorded tool calls for observability
    runs = [r for r in container.store.runs.values() if r.investigation_id == inv.investigation_id]
    assert len(runs) == 1
    assert runs[0].status == "COMPLETED"
    assert [t["name"] for t in runs[0].tool_calls] == [
        "get_transaction",
        "get_ledger_entry",
        "get_settlement",
        "get_webhook_events",
        "search_logs",
    ]


@pytest.mark.asyncio
async def test_human_approval_scenario(container):
    result, inv, incident = await _run(container, _event("TX-847292", "evt-h1"))
    assert inv.final_status == "AWAITING_APPROVAL"
    assert inv.status == InvestigationStatus.HUMAN_APPROVAL_REQUIRED.value
    assert inv.policy_decision == "HUMAN_APPROVAL_REQUIRED"
    assert incident.status == IncidentStatus.AWAITING_APPROVAL.value

    # NOT remediated autonomously
    settlement = container.simulator.get_settlement("TX-847292")
    assert settlement.status == "FAILED"
    assert settlement.retry_count == 0
    assert container.store.list_actions_for_transaction("TX-847292") == []


@pytest.mark.asyncio
async def test_denied_scenario(container):
    result, inv, incident = await _run(container, _event("TX-847293", "evt-d1"))
    assert inv.final_status == "DENIED"
    assert inv.policy_decision == "DENIED"
    assert incident.status == IncidentStatus.DENIED.value
    settlement = container.simulator.get_settlement("TX-847293")
    assert settlement.retry_count == 5  # unchanged


@pytest.mark.asyncio
async def test_failed_remediation_is_not_falsely_reported(settings):
    # Provider stays down -> retry fails -> REMEDIATION_FAILED, never RESOLVED
    c = Container(settings, provider=MockSettlementProvider(fail_next_retries=1))
    c.seed_if_empty()
    result, inv, incident = await _run(c, _event("TX-847291", "evt-f1"))
    assert inv.final_status == "REMEDIATION_FAILED"
    assert inv.status == InvestigationStatus.COMPLETED.value
    assert incident.status == IncidentStatus.REMEDIATION_FAILED.value
    settlement = c.simulator.get_settlement("TX-847291")
    assert settlement.status == "FAILED"
    assert settlement.retry_count == 1
    assert incident.resolved_at is None
    codes = [t.code for t in inv.timeline]
    assert "REMEDIATION_FAILED" in codes


@pytest.mark.asyncio
async def test_verification_failure_blocks_resolution(container):
    # Tamper the ledger so post-remediation verification cannot pass
    ledger = container.simulator.get_ledger_entry("TX-847291")
    ledger.captured_amount = ledger.captured_amount - 100
    container.store.upsert_ledger_entry(ledger)

    result, inv, incident = await _run(container, _event("TX-847291", "evt-v1"))
    assert inv.final_status == "VERIFICATION_FAILED"
    assert inv.verification.get("consistent") is False
    assert incident.status == IncidentStatus.VERIFICATION_FAILED.value
    assert incident.resolved_at is None
    # settlement WAS retried but the incident must not be marked resolved
    assert container.simulator.get_settlement("TX-847291").status == "SUCCESS"
    assert container.simulator.get_ledger_entry("TX-847291").status == "CAPTURED"


@pytest.mark.asyncio
async def test_duplicate_event_no_double_remediation(container):
    r1 = await container.event_handler.handle(_event("TX-847291", "evt-dup"))
    assert r1.status == "processed"
    assert container.simulator.get_settlement("TX-847291").retry_count == 1

    r2 = await container.event_handler.handle(_event("TX-847291", "evt-dup"))
    assert r2.status == "duplicate"
    assert r2.investigation_id == r1.investigation_id
    assert container.simulator.get_settlement("TX-847291").retry_count == 1
    assert len(container.store.list_investigations()) == 1


@pytest.mark.asyncio
async def test_second_event_after_resolution_is_denied(container):
    """A fresh settlement_failed event after resolution must not re-execute."""
    await container.event_handler.handle(_event("TX-847291", "evt-1"))
    assert container.simulator.get_settlement("TX-847291").retry_count == 1

    await container.event_handler.handle(_event("TX-847291", "evt-2"))
    # prior successful remediation exists -> policy DENIED, no second retry
    assert container.simulator.get_settlement("TX-847291").retry_count == 1
    investigations = container.store.list_investigations()
    assert len(investigations) == 2
    assert investigations[0].final_status == "DENIED"


@pytest.mark.asyncio
async def test_unknown_transaction_rejected(container):
    result = await container.event_handler.handle(
        PaymentEvent(event_id="evt-x", event_type="payment.settlement_failed", transaction_id="TX-NOPE")
    )
    assert result.status == "invalid"


@pytest.mark.asyncio
async def test_unknown_event_type_rejected(container):
    result = await container.event_handler.handle(
        PaymentEvent(event_id="evt-x2", event_type="payment.alien_event", transaction_id="TX-847291")
    )
    assert result.status == "invalid"
