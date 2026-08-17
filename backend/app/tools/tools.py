# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""The tools TRACE's agent (and workflow) uses to investigate and act.

Tools are plain functions with typed signatures - ADK wraps them into
FunctionTools and derives the JSON schema from the signature + docstring.
They are called by the LLM during investigation and by the deterministic
workflow nodes for execution/verification (same code path, same audit).

Conventions:
  * every return value is a dict with a ``status`` key ("success" or
    "error"); errors are never reported as success.
  * read tools record an audit event (TRANSACTION_RETRIEVED, ...).
  * ``retry_settlement`` re-evaluates the safety policy and records the
    action BEFORE executing (record-before-execute) for idempotency.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Optional

from google.adk.tools import ToolContext

from app.domain.enums import (
    AuditAction,
    IncidentStatus,
    PolicyDecision,
)
from app.domain.models import (
    Action,
    Incident,
    Investigation,
)
from app.policies import SafetyPolicy
from app.repositories.base import TraceStore
from app.services.audit import AuditService
from app.services.simulator import PaymentSimulator
from app.utils import new_id

_TX_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$")


def _validate_tx_id(transaction_id: str) -> Optional[str]:
    if not transaction_id or not isinstance(transaction_id, str):
        return "transaction_id must be a non-empty string"
    if not _TX_ID_RE.match(transaction_id):
        return "transaction_id must match [A-Za-z0-9][A-Za-z0-9_-]{1,63}"
    return None


def _ctx_info(tool_context: Optional[ToolContext]) -> dict[str, Any]:
    """Extract run/investigation context ADK injects into tools.

    ADK's ``tool_context.state`` is a dict-like ``State`` object; ``.get``
    works on it and on plain dicts alike.
    """
    state = getattr(tool_context, "state", None) or {}
    info: dict[str, Any] = {}
    info["investigation_id"] = state.get("investigation_id")
    info["transaction_id"] = state.get("transaction_id")
    info["event_id"] = state.get("event_id")
    info["run_id"] = getattr(tool_context, "run_id", None)
    return info


class ToolFactory:
    """Builds the tool set bound to the app's services."""

    def __init__(
        self,
        simulator: PaymentSimulator,
        store: TraceStore,
        audit: AuditService,
        policy: SafetyPolicy,
    ) -> None:
        self.simulator = simulator
        self.store = store
        self.audit = audit
        self.policy = policy

    # -- reads ---------------------------------------------------------------

    def get_transaction(self, transaction_id: str, tool_context: ToolContext | None = None) -> dict:
        """Retrieves the payment transaction record for a transaction id.

        Args:
            transaction_id (str): The transaction id, e.g. "TX-847291".

        Returns:
            dict: The transaction with amount, currency, payment status
            and method, or an error dict when the transaction does not exist.
        """
        err = _validate_tx_id(transaction_id)
        if err:
            return {"status": "error", "error": "INVALID_ARGUMENT", "message": err}
        tx = self.simulator.get_transaction(transaction_id)
        if tx is None:
            return {"status": "error", "error": "NOT_FOUND", "message": f"Transaction {transaction_id} not found"}
        self.audit.record(
            AuditAction.TRANSACTION_RETRIEVED.value,
            resource_type="transaction",
            resource_id=transaction_id,
            transaction_id=transaction_id,
            investigation_id=_ctx_info(tool_context)["investigation_id"],
            run_id=_ctx_info(tool_context)["run_id"],
            detail={"payment_status": tx.payment_status, "amount": tx.amount, "currency": tx.currency},
        )
        return {"status": "success", "transaction": tx.model_dump(mode="json")}

    def get_ledger_entry(self, transaction_id: str, tool_context: ToolContext | None = None) -> dict:
        """Retrieves the ledger entry for a transaction id.

        Args:
            transaction_id (str): The transaction id, e.g. "TX-847291".

        Returns:
            dict: The ledger entry with its status (e.g. CAPTURED) and
            captured amount.
        """
        err = _validate_tx_id(transaction_id)
        if err:
            return {"status": "error", "error": "INVALID_ARGUMENT", "message": err}
        entry = self.simulator.get_ledger_entry(transaction_id)
        if entry is None:
            return {"status": "error", "error": "NOT_FOUND", "message": f"Ledger entry for {transaction_id} not found"}
        self.audit.record(
            AuditAction.LEDGER_CHECKED.value,
            resource_type="ledger",
            resource_id=transaction_id,
            transaction_id=transaction_id,
            investigation_id=_ctx_info(tool_context)["investigation_id"],
            run_id=_ctx_info(tool_context)["run_id"],
            detail={"status": entry.status, "captured_amount": entry.captured_amount},
        )
        return {"status": "success", "ledger_entry": entry.model_dump(mode="json")}

    def get_settlement(self, transaction_id: str, tool_context: ToolContext | None = None) -> dict:
        """Retrieves the settlement record for a transaction id.

        Args:
            transaction_id (str): The transaction id, e.g. "TX-847291".

        Returns:
            dict: The settlement with status, failure reason, retry count,
            retryable flag and idempotency key state.
        """
        err = _validate_tx_id(transaction_id)
        if err:
            return {"status": "error", "error": "INVALID_ARGUMENT", "message": err}
        settlement = self.simulator.get_settlement(transaction_id)
        if settlement is None:
            return {"status": "error", "error": "NOT_FOUND", "message": f"Settlement for {transaction_id} not found"}
        self.audit.record(
            AuditAction.SETTLEMENT_CHECKED.value,
            resource_type="settlement",
            resource_id=transaction_id,
            transaction_id=transaction_id,
            investigation_id=_ctx_info(tool_context)["investigation_id"],
            run_id=_ctx_info(tool_context)["run_id"],
            detail={
                "status": settlement.status,
                "failure_reason": settlement.failure_reason,
                "retry_count": settlement.retry_count,
                "retryable": settlement.retryable,
            },
        )
        return {"status": "success", "settlement": settlement.model_dump(mode="json")}

    def get_webhook_events(self, transaction_id: str, tool_context: ToolContext | None = None) -> dict:
        """Retrieves webhook delivery events for a transaction id.

        Args:
            transaction_id (str): The transaction id, e.g. "TX-847291".

        Returns:
            dict: The webhook events with delivery status and attempts.
        """
        err = _validate_tx_id(transaction_id)
        if err:
            return {"status": "error", "error": "INVALID_ARGUMENT", "message": err}
        events = self.simulator.get_webhook_events(transaction_id)
        self.audit.record(
            AuditAction.WEBHOOK_CHECKED.value,
            resource_type="webhook",
            resource_id=transaction_id,
            transaction_id=transaction_id,
            investigation_id=_ctx_info(tool_context)["investigation_id"],
            run_id=_ctx_info(tool_context)["run_id"],
            detail={"events": [e.model_dump(mode="json") for e in events]},
        )
        return {
            "status": "success",
            "webhook_events": [e.model_dump(mode="json") for e in events],
            "count": len(events),
        }

    def search_logs(
        self,
        transaction_id: str,
        limit: int = 20,
        source: Optional[str] = None,
        level: Optional[str] = None,
        tool_context: ToolContext | None = None,
    ) -> dict:
        """Searches infrastructure and application logs for a transaction id.

        Args:
            transaction_id (str): The transaction id, e.g. "TX-847291".
            limit (int, optional): Maximum number of log lines to return.
                Defaults to 20.
            source (str, optional): Filter by log source, e.g.
                "settlement-service". Defaults to None (all sources).
            level (str, optional): Filter by level (DEBUG, INFO, WARN,
                ERROR). Defaults to None (all levels).

        Returns:
            dict: Matching log lines, most recent first.
        """
        err = _validate_tx_id(transaction_id)
        if err:
            return {"status": "error", "error": "INVALID_ARGUMENT", "message": err}
        logs = self.simulator.search_logs(
            transaction_id,
            limit=min(max(int(limit), 1), 100),
            source=source,
            level=level,
        )
        self.audit.record(
            AuditAction.LOGS_ANALYZED.value,
            resource_type="logs",
            resource_id=transaction_id,
            transaction_id=transaction_id,
            investigation_id=_ctx_info(tool_context)["investigation_id"],
            run_id=_ctx_info(tool_context)["run_id"],
            detail={"count": len(logs), "sources": sorted({l.source for l in logs})},
        )
        return {
            "status": "success",
            "logs": [l.model_dump(mode="json") for l in logs],
            "count": len(logs),
        }

    # -- incidents -------------------------------------------------------------

    def get_incident(self, incident_id: str, tool_context: ToolContext | None = None) -> dict:
        """Retrieves an incident by id.

        Args:
            incident_id (str): The incident id, e.g. "inc-a1b2c3d4".

        Returns:
            dict: The incident record with its status and linked investigation.
        """
        if not incident_id:
            return {"status": "error", "error": "INVALID_ARGUMENT", "message": "incident_id is required"}
        incident = self.store.get_incident(incident_id)
        if incident is None:
            return {"status": "error", "error": "NOT_FOUND", "message": f"Incident {incident_id} not found"}
        return {"status": "success", "incident": incident.model_dump(mode="json")}

    def create_incident(
        self,
        transaction_id: str,
        event_type: str,
        failure_reason: Optional[str] = None,
        tool_context: ToolContext | None = None,
    ) -> dict:
        """Creates a new incident for a transaction.

        Args:
            transaction_id (str): The transaction id, e.g. "TX-847291".
            event_type (str): The payment event type that caused the
                incident, e.g. "payment.settlement_failed".
            failure_reason (str, optional): A short failure reason, e.g.
                "PROVIDER_TIMEOUT".

        Returns:
            dict: The created incident.
        """
        err = _validate_tx_id(transaction_id)
        if err:
            return {"status": "error", "error": "INVALID_ARGUMENT", "message": err}
        if not event_type or not isinstance(event_type, str):
            return {"status": "error", "error": "INVALID_ARGUMENT", "message": "event_type is required"}
        incident = Incident(
            incident_id=new_id("inc"),
            event_id="",
            event_type=event_type,
            transaction_id=transaction_id,
            status=IncidentStatus.OPEN.value,
            failure_reason=failure_reason,
        )
        self.store.create_incident(incident)
        return {"status": "success", "incident": incident.model_dump(mode="json")}

    def update_incident(
        self,
        incident_id: str,
        status: Optional[str] = None,
        failure_reason: Optional[str] = None,
        tool_context: ToolContext | None = None,
    ) -> dict:
        """Updates an incident's status or failure reason.

        Args:
            incident_id (str): The incident id.
            status (str, optional): New incident status, e.g. "RESOLVED".
            failure_reason (str, optional): Updated failure reason.

        Returns:
            dict: The updated incident.
        """
        if not incident_id:
            return {"status": "error", "error": "INVALID_ARGUMENT", "message": "incident_id is required"}
        incident = self.store.get_incident(incident_id)
        if incident is None:
            return {"status": "error", "error": "NOT_FOUND", "message": f"Incident {incident_id} not found"}
        if status:
            if status not in IncidentStatus._value2member_map_:
                return {"status": "error", "error": "INVALID_ARGUMENT", "message": f"Unknown status {status}"}
            incident.status = status
            if status == IncidentStatus.RESOLVED.value and incident.resolved_at is None:
                from app.utils import utcnow

                incident.resolved_at = utcnow()
        if failure_reason is not None:
            incident.failure_reason = failure_reason
        self.store.update_incident(incident)
        return {"status": "success", "incident": incident.model_dump(mode="json")}

    # -- action ------------------------------------------------------------------

    def retry_settlement(
        self,
        transaction_id: str,
        idempotency_key: Optional[str] = None,
        tool_context: ToolContext | None = None,
    ) -> dict:
        """Retries settlement for a transaction, guarded by the safety policy.

        Automatically permitted only when the safety policy approves
        (payment SUCCESS, ledger CAPTURED, settlement FAILED + retryable,
        retries below max, idempotency key available, no prior successful
        remediation). Otherwise returns a blocked result and never executes.

        Args:
            transaction_id (str): The transaction id, e.g. "TX-847291".
            idempotency_key (str, optional): Key to make the retry
                idempotent. Generated deterministically when omitted.

        Returns:
            dict: The settlement result, or a blocked decision when the
            safety policy did not approve execution.
        """
        err = _validate_tx_id(transaction_id)
        if err:
            return {"status": "error", "error": "INVALID_ARGUMENT", "message": err}

        info = _ctx_info(tool_context)
        tx = self.simulator.get_transaction(transaction_id)
        ledger = self.simulator.get_ledger_entry(transaction_id)
        settlement = self.simulator.get_settlement(transaction_id)

        if tx is None or settlement is None:
            return {"status": "error", "error": "NOT_FOUND", "message": f"Transaction {transaction_id} not found"}

        # 1. Safety policy gate (deterministic, recorded as evidence)
        result = self.policy.evaluate(tx, ledger, settlement)
        self.audit.record(
            AuditAction.SAFETY_POLICY_EVALUATED.value,
            resource_type="settlement",
            resource_id=transaction_id,
            transaction_id=transaction_id,
            investigation_id=info["investigation_id"],
            run_id=info["run_id"],
            detail={
                "decision": result.decision,
                "checks": [c.__dict__ for c in result.checks],
                "reasons": result.reasons,
            },
        )
        if result.decision != PolicyDecision.APPROVED.value:
            return {
                "status": "blocked",
                "decision": result.decision,
                "message": "Remediation not executed - safety policy did not approve",
                "checks": [c.__dict__ for c in result.checks],
                "reasons": result.reasons,
            }

        # 2. Idempotency: derive a stable key and check for prior execution.
        # The key is derived from the event_id (stable across Pub/Sub
        # redeliveries), so a crash-and-redeliver can never execute twice.
        if not idempotency_key:
            event_id = _ctx_info(tool_context).get("event_id")
            if event_id:
                idempotency_key = f"retry-{transaction_id}-{event_id}"
            else:
                suffix = (info["investigation_id"] or new_id("inv"))[-8:]
                idempotency_key = f"retry-{transaction_id}-{suffix}"

        for action in self.store.list_actions_for_transaction(transaction_id):
            if action.payload.get("idempotency_key") != idempotency_key:
                continue
            if action.status == "SUCCEEDED":
                self.audit.record(
                    AuditAction.ACTION_RECORDED.value,
                    resource_type="action",
                    resource_id=action.action_id,
                    transaction_id=transaction_id,
                    investigation_id=info["investigation_id"],
                    run_id=info["run_id"],
                    detail={"message": "Duplicate remediation attempt skipped (idempotency)", "action_id": action.action_id},
                )
                return {
                    "status": "success",
                    "already_executed": True,
                    "message": "Remediation already executed for this idempotency key - skipped",
                    "action_id": action.action_id,
                }
            if action.status == "PENDING":
                self.audit.record(
                    AuditAction.ACTION_RECORDED.value,
                    resource_type="action",
                    resource_id=action.action_id,
                    transaction_id=transaction_id,
                    investigation_id=info["investigation_id"],
                    run_id=info["run_id"],
                    detail={"message": "Remediation already in flight for this idempotency key - skipped", "action_id": action.action_id},
                )
                return {
                    "status": "blocked",
                    "already_in_flight": True,
                    "message": "Remediation already in flight for this idempotency key - skipped",
                    "action_id": action.action_id,
                }

        # 3. Record the action BEFORE execution (record-before-execute)
        action = Action(
            action_id=new_id("act"),
            investigation_id=info["investigation_id"] or "",
            transaction_id=transaction_id,
            action_type="SETTLEMENT_RETRY",
            status="PENDING",
            idempotency_key=idempotency_key,
            payload={"transaction_id": transaction_id, "idempotency_key": idempotency_key},
        )
        self.store.create_action(action)
        self.audit.record(
            AuditAction.REMEDIATION_STARTED.value,
            resource_type="action",
            resource_id=action.action_id,
            transaction_id=transaction_id,
            investigation_id=info["investigation_id"],
            run_id=info["run_id"],
            detail={"action_type": "SETTLEMENT_RETRY", "idempotency_key": idempotency_key},
        )

        # 4. Execute
        outcome = self.simulator.retry_settlement(transaction_id, idempotency_key)
        action.result = outcome
        if outcome["status"] == "success":
            action.status = "SUCCEEDED"
            action.completed_at = _now_or_none()
            self.store.update_action(action)
            self.audit.record(
                AuditAction.REMEDIATION_COMPLETED.value,
                resource_type="action",
                resource_id=action.action_id,
                transaction_id=transaction_id,
                investigation_id=info["investigation_id"],
                run_id=info["run_id"],
                detail={"action_type": "SETTLEMENT_RETRY", "idempotency_key": idempotency_key, "outcome": outcome},
            )
        else:
            action.status = "FAILED"
            action.error = outcome.get("message")
            self.store.update_action(action)
            self.audit.record(
                AuditAction.REMEDIATION_FAILED.value,
                resource_type="action",
                resource_id=action.action_id,
                transaction_id=transaction_id,
                investigation_id=info["investigation_id"],
                run_id=info["run_id"],
                detail={"action_type": "SETTLEMENT_RETRY", "error": outcome.get("error"), "message": outcome.get("message")},
            )
        outcome["action_id"] = action.action_id
        outcome["idempotency_key"] = idempotency_key
        return outcome

    def verify_transaction_state(self, transaction_id: str, tool_context: ToolContext | None = None) -> dict:
        """Verifies the final state of a transaction after remediation.

        Checks settlement status and ledger consistency; marks the ledger
        CONSISTENT when settlement succeeded and amounts match.

        Args:
            transaction_id (str): The transaction id, e.g. "TX-847291".

        Returns:
            dict: Verification result with settlement and ledger status.
        """
        err = _validate_tx_id(transaction_id)
        if err:
            return {"status": "error", "error": "INVALID_ARGUMENT", "message": err}
        info = _ctx_info(tool_context)
        self.audit.record(
            AuditAction.VERIFICATION_STARTED.value,
            resource_type="transaction",
            resource_id=transaction_id,
            transaction_id=transaction_id,
            investigation_id=info["investigation_id"],
            run_id=info["run_id"],
        )
        result = self.simulator.verify_transaction_state(transaction_id)
        self.audit.record(
            AuditAction.VERIFICATION_COMPLETED.value,
            resource_type="transaction",
            resource_id=transaction_id,
            transaction_id=transaction_id,
            investigation_id=info["investigation_id"],
            run_id=info["run_id"],
            detail={"consistent": result.get("consistent"), "settlement_status": result.get("settlement_status")},
        )
        return result

    def create_investigation_report(self, investigation_id: str, tool_context: ToolContext | None = None) -> dict:
        """Creates a human-readable investigation report from the recorded evidence.

        Args:
            investigation_id (str): The investigation id.

        Returns:
            dict: The generated report text plus structured summary.
        """
        if not investigation_id:
            return {"status": "error", "error": "INVALID_ARGUMENT", "message": "investigation_id is required"}
        inv = self.store.get_investigation(investigation_id)
        if inv is None:
            return {"status": "error", "error": "NOT_FOUND", "message": f"Investigation {investigation_id} not found"}
        report = _build_report(inv)
        inv.report = report
        self.store.update_investigation(inv)
        self.audit.record(
            AuditAction.REPORT_CREATED.value,
            resource_type="investigation",
            resource_id=investigation_id,
            investigation_id=investigation_id,
            transaction_id=inv.transaction_id,
            detail={"report_length": len(report)},
        )
        return {"status": "success", "investigation_id": investigation_id, "report": report}


def _now_or_none() -> Any:
    from app.utils import utcnow

    return utcnow()


def _build_report(inv: Investigation) -> str:
    """Deterministic report assembled from recorded investigation facts."""
    lines = [
        f"# Investigation Report - {inv.investigation_id}",
        "",
        f"**Transaction:** {inv.transaction_id}",
        f"**Incident:** {inv.incident_id}",
        f"**Trigger:** {inv.trigger.get('event_type', 'n/a')}",
        f"**Final status:** {inv.final_status or inv.status}",
        "",
        "## Evidence",
    ]
    for item in inv.evidence:
        lines.append(f"- [{item.step}] {item.tool}: {item.summary}")
    lines.append("")
    lines.append("## Root Cause")
    lines.append(f"- **Root cause:** {inv.root_cause or 'n/a'}")
    lines.append(f"- **Confidence:** {inv.confidence or 0.0}")
    if inv.reasoning:
        lines.append(f"- **Reasoning:** {inv.reasoning}")
    lines.append("")
    lines.append("## Remediation")
    lines.append(f"- **Policy decision:** {inv.policy_decision or 'n/a'}")
    if inv.executed_action:
        executed = inv.executed_action
        lines.append(f"- **Executed action:** {executed.get('action_type', 'n/a')}")
        lines.append(f"- **Action status:** {executed.get('status', 'n/a')}")
        if executed.get("result"):
            lines.append(f"- **Result:** {executed['result']}")
    lines.append("")
    lines.append("## Verification")
    if inv.verification:
        lines.append(f"- **Verification:** {inv.verification.get('message', 'n/a')}")
        lines.append(f"- **Settlement:** {inv.verification.get('settlement_status', 'n/a')}")
        lines.append(f"- **Ledger:** {inv.verification.get('ledger_status', 'n/a')}")
        lines.append(f"- **Consistent:** {inv.verification.get('consistent', 'n/a')}")
    return "\n".join(lines)


def build_trace_tools(factory: ToolFactory) -> list[Callable[..., Any]]:
    """Returns the tools ADK agents/workflow nodes receive."""
    return [
        factory.get_transaction,
        factory.get_ledger_entry,
        factory.get_settlement,
        factory.get_webhook_events,
        factory.search_logs,
        factory.get_incident,
        factory.create_incident,
        factory.update_incident,
        factory.retry_settlement,
        factory.verify_transaction_state,
        factory.create_investigation_report,
    ]
