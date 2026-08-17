# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""The TRACE workflow - an ADK 2 graph combining Gemini reasoning with
deterministic stages.

Only the investigator (tool routing) and the analyzer (root-cause
synthesis) are LLM agents; every safety, idempotency and verification
decision is deterministic code. Each stage writes to the investigation
record and audit log as it runs, so the dashboard renders the live
timeline.

Edges:
    START -> load_incident -> investigator -> correlate_evidence
          -> analyzer -> evaluate_policy -> decision_router
          -> { APPROVED: execute_remediation -> execution_router
                 -> { VERIFY: verify_outcome -> finalize
                    , FAILED: finalize_failed }
             , HUMAN_APPROVAL_REQUIRED: request_human_approval
             , DENIED: deny_remediation }
"""

from __future__ import annotations

import json
from typing import Any, Optional

from google.adk import Agent, Context, Event, Workflow

from app.agents.payloads import (
    EvidenceCorrelation,
    ExecutionResult,
    InvestigationContext,
    InvestigationSummary,
    PolicyEvaluation,
    RootCauseAnalysis,
    TraceState,
    VerificationResult,
)
from app.agents.resilient_llm import ResilientLlm
from app.agents.scripted_llm import ScriptedAnalyzerLlm, ScriptedInvestigatorLlm
from app.config import Settings
from app.domain.enums import AuditAction, IncidentStatus, InvestigationStatus, PolicyDecision
from app.domain.models import EvidenceItem, Incident, Investigation
from app.policies import SafetyPolicy
from app.repositories.base import TraceStore
from app.services.audit import AuditService
from app.services.simulator import PaymentSimulator
from app.tools.tools import ToolFactory
from app.utils import utcnow

USER = "trace-system"

INVESTIGATOR_INSTRUCTION = """\
You are the investigation agent of TRACE, an autonomous payment operations investigator.
You are given an InvestigationContext containing a transaction id.

Investigate the transaction AUTONOMOUSLY by calling every one of these tools in order:
1. get_transaction - retrieve the payment transaction record.
2. get_ledger_entry - check the ledger status.
3. get_settlement - check settlement status and failure reason.
4. get_webhook_events - check webhook delivery status.
5. search_logs - find relevant infrastructure/application log lines.

Rules:
- Call the tools yourself. Do not ask the user to run anything.
- NEVER invent facts. Only report exactly what the tools returned.
- If a tool returns an error, record that as evidence with the error message.
Finally, produce an InvestigationSummary containing every piece of evidence you collected.
"""

ANALYZER_INSTRUCTION = """\
You are the root-cause analyst of TRACE.
You are given correlated evidence facts gathered by tools.

Determine the likely root cause of the payment incident:
- Base your conclusion ONLY on the provided facts. Never invent facts.
- Set supporting_evidence to the specific facts that support your conclusion.
- Set confidence (0.0-1.0) based on how strongly the evidence supports the conclusion.
- If the settlement failure reason is PROVIDER_TIMEOUT and the failure is retryable,
  conclude "Settlement provider timeout".
Output a structured RootCauseAnalysis.
"""


class TraceWorkflowBuilder:
    """Builds the ADK workflow, binding the app's services to its nodes."""

    def __init__(
        self,
        factory: ToolFactory,
        simulator: PaymentSimulator,
        store: TraceStore,
        audit: AuditService,
        policy: SafetyPolicy,
        settings: Settings,
    ) -> None:
        self.factory = factory
        self.simulator = simulator
        self.store = store
        self.audit = audit
        self.policy = policy
        self.settings = settings

    # ------------------------------------------------------------------
    # model selection
    # ------------------------------------------------------------------
    def _model(self, which: str) -> Any:
        mode = self.settings.effective_model_mode
        if mode == "gemini":
            model = (
                self.settings.gemini_model
                if which == "investigator"
                else self.settings.gemini_model_complex
            )
            # Wrap Gemini so a quota/5xx mid-run falls back to the
            # deterministic scripted model instead of failing the whole
            # investigation (live-demo resilience; non-transient errors
            # still surface).
            return ResilientLlm(model=model, role=which)
        if which == "investigator":
            return ScriptedInvestigatorLlm()
        return ScriptedAnalyzerLlm()

    # ------------------------------------------------------------------
    # node helpers
    # ------------------------------------------------------------------
    def _state(self, ctx: Context) -> Any:
        """ADK's ctx.state is a dict-like ``State`` object (supports .get)."""
        return getattr(ctx, "state", None) or {}

    def _investigation(self, ctx: Context) -> Optional[Investigation]:
        inv_id = self._state(ctx).get("investigation_id") or ""
        return self.store.get_investigation(inv_id) if inv_id else None

    def _incident(self, inv: Investigation) -> Optional[Incident]:
        return self.store.get_incident(inv.incident_id) if inv.incident_id else None

    # ------------------------------------------------------------------
    # stages
    # ------------------------------------------------------------------
    def load_incident(self, node_input: str, ctx: Context) -> InvestigationContext:
        """Parse the triggering event and open the investigation (audited)."""
        event: dict[str, Any] = {}
        if node_input:
            try:
                event = json.loads(node_input) if isinstance(node_input, str) else {}
            except (json.JSONDecodeError, TypeError):
                event = {}
        state = self._state(ctx)
        inv_id = state.get("investigation_id") or event.get("investigation_id") or ""
        inc_id = state.get("incident_id") or event.get("incident_id") or ""
        tx_id = state.get("transaction_id") or event.get("transaction_id") or ""
        event_type = state.get("event_type") or event.get("event_type") or ""

        if inc_id:
            incident = self.store.get_incident(inc_id)
            if incident and incident.status == IncidentStatus.OPEN.value:
                incident.status = IncidentStatus.INVESTIGATING.value
                self.store.update_incident(incident)

        self.audit.record(
            AuditAction.INVESTIGATION_STARTED.value,
            resource_type="investigation",
            resource_id=inv_id,
            investigation_id=inv_id,
            transaction_id=tx_id,
            run_id=getattr(ctx, "run_id", None),
            detail={"trigger_event_type": event_type, "incident_id": inc_id},
        )
        return InvestigationContext(
            investigation_id=inv_id,
            incident_id=inc_id,
            transaction_id=tx_id,
            event_type=event_type,
        )

    def correlate_evidence(self, node_input: InvestigationSummary, ctx: Context) -> EvidenceCorrelation:
        """Deterministically assemble tool results into correlated facts.

        Facts are re-read from the store (the tools' own source of truth)
        rather than trusting the model's echo of what the tools returned -
        facts come from tools, never from the model. The model's evidence
        list is persisted (with timestamps stamped here) for the UI.
        """
        inv = self._investigation(ctx)
        if inv:
            for draft in node_input.evidence:
                item = EvidenceItem(
                    step=draft.step,
                    tool=draft.tool,
                    transaction_id=draft.transaction_id,
                    summary=draft.summary,
                    data=draft.data,
                )
                self.store.add_evidence(inv.investigation_id, item)
            self.store.update_investigation(inv)
        facts = self._read_facts(node_input.transaction_id)
        correlation = EvidenceCorrelation(**facts)
        self.audit.record(
            AuditAction.EVIDENCE_CORRELATED.value,
            resource_type="investigation",
            resource_id=inv.investigation_id if inv else "",
            investigation_id=inv.investigation_id if inv else None,
            transaction_id=node_input.transaction_id,
            run_id=getattr(ctx, "run_id", None),
            detail={
                "evidence_count": len(node_input.evidence),
                "settlement_status": correlation.settlement_status,
            },
        )
        return correlation

    def evaluate_policy(self, node_input: RootCauseAnalysis, ctx: Context) -> PolicyEvaluation:
        """Record the root cause and evaluate the deterministic safety policy."""
        tx_id = node_input.transaction_id
        tx = self.simulator.get_transaction(tx_id)
        ledger = self.simulator.get_ledger_entry(tx_id)
        settlement = self.simulator.get_settlement(tx_id)
        result = self.policy.evaluate(tx, ledger, settlement)

        inv = self._investigation(ctx)
        if inv:
            inv.root_cause = node_input.root_cause
            inv.root_cause_code = node_input.root_cause_code
            inv.confidence = node_input.confidence
            inv.reasoning = node_input.reasoning
            inv.supporting_evidence = node_input.supporting_evidence
            inv.policy_decision = result.decision
            if result.decision == PolicyDecision.APPROVED.value:
                inv.recommended_action = "SETTLEMENT_RETRY"
            elif result.decision == PolicyDecision.HUMAN_APPROVAL_REQUIRED.value:
                inv.recommended_action = "SETTLEMENT_RETRY (requires approval)"
            else:
                inv.recommended_action = "NONE"
            self.store.update_investigation(inv)

        run_id = getattr(ctx, "run_id", None)
        self.audit.record(
            AuditAction.ROOT_CAUSE_IDENTIFIED.value,
            resource_type="investigation",
            resource_id=inv.investigation_id if inv else "",
            investigation_id=inv.investigation_id if inv else None,
            transaction_id=tx_id,
            run_id=run_id,
            detail={
                "root_cause": node_input.root_cause,
                "root_cause_code": node_input.root_cause_code,
                "confidence": node_input.confidence,
            },
        )
        self.audit.record(
            AuditAction.SAFETY_POLICY_EVALUATED.value,
            resource_type="investigation",
            resource_id=inv.investigation_id if inv else "",
            investigation_id=inv.investigation_id if inv else None,
            transaction_id=tx_id,
            run_id=run_id,
            detail={"decision": result.decision, "reasons": result.reasons},
        )
        return PolicyEvaluation(
            transaction_id=tx_id,
            decision=result.decision,
            checks=[c.__dict__ for c in result.checks],
            reasons=result.reasons,
        )

    def decision_router(self, node_input: Optional[PolicyEvaluation], ctx: Context) -> Event:
        if node_input is None:
            return Event(message="Policy decision: HUMAN_APPROVAL_REQUIRED", route=[PolicyDecision.HUMAN_APPROVAL_REQUIRED.value])
        return Event(message=f"Policy decision: {node_input.decision}", route=[node_input.decision])

    def execute_remediation(self, ctx: Context) -> ExecutionResult:
        """Execute the approved remediation via the guarded retry tool."""
        state = self._state(ctx)
        tx_id = state.get("transaction_id") or ""
        inv = self._investigation(ctx)
        if inv:
            tx_id = tx_id or inv.transaction_id
            incident = self._incident(inv)
            if incident:
                incident.status = IncidentStatus.REMEDIATING.value
                self.store.update_incident(incident)

        result = self.factory.retry_settlement(tx_id, None, tool_context=ctx)
        if inv:
            inv.executed_action = {
                "action_type": "SETTLEMENT_RETRY",
                "status": "SUCCEEDED" if result["status"] == "success" else "FAILED",
                "action_id": result.get("action_id"),
                "idempotency_key": result.get("idempotency_key"),
                "result": result,
            }
            self.store.update_investigation(inv)

        status = "success" if result["status"] == "success" else "error"
        return ExecutionResult(
            transaction_id=tx_id,
            status=status,
            message=result.get("message", ""),
            action_id=result.get("action_id"),
            idempotency_key=result.get("idempotency_key"),
        )

    def execution_router(self, node_input: Optional[ExecutionResult], ctx: Context) -> Event:
        status = node_input.status if node_input else "error"
        route = "VERIFY" if status == "success" else "FAILED"
        return Event(message=f"Remediation execution: {status}", route=[route])

    def verify_outcome(self, ctx: Context) -> VerificationResult:
        """Verify settlement + ledger consistency after remediation.

        Runs after the execution router (which emits an Event with no
        output), so it reads the transaction id from session state.
        """
        state = self._state(ctx)
        tx_id = state.get("transaction_id") or ""
        inv = self._investigation(ctx)
        if inv:
            tx_id = tx_id or inv.transaction_id
        result = self.factory.verify_transaction_state(tx_id, tool_context=ctx)
        if inv:
            inv.verification = result
            self.store.update_investigation(inv)
        return VerificationResult(
            transaction_id=tx_id,
            passed=bool(result.get("consistent")),
            settlement_status=result.get("settlement_status", "UNKNOWN"),
            ledger_status=result.get("ledger_status", "UNKNOWN"),
            message=result.get("message", ""),
        )

    def finalize(self, node_input: Optional[VerificationResult], ctx: Context) -> Event:
        """Close the investigation and resolve (or fail) the incident."""
        inv = self._investigation(ctx)
        if inv is None:
            return Event(message="Investigation record not found - cannot finalize")
        if node_input is None:
            node_input = VerificationResult(
                transaction_id=inv.transaction_id,
                passed=False,
                settlement_status="UNKNOWN",
                ledger_status="UNKNOWN",
                message="Verification result missing - treating as failed",
            )
        inv.completed_at = utcnow()
        inv.status = InvestigationStatus.COMPLETED.value
        incident = self._incident(inv)
        run_id = getattr(ctx, "run_id", None)

        if node_input.passed:
            inv.final_status = "RESOLVED"
            if incident:
                incident.status = IncidentStatus.RESOLVED.value
                incident.resolved_at = utcnow()
                self.store.update_incident(incident)
            self.audit.record(
                AuditAction.INCIDENT_RESOLVED.value,
                resource_type="incident",
                resource_id=incident.incident_id if incident else "",
                investigation_id=inv.investigation_id,
                transaction_id=inv.transaction_id,
                run_id=run_id,
                detail={"settlement_status": node_input.settlement_status, "ledger_status": node_input.ledger_status},
            )
            message = "Incident resolved: settlement successful and ledger consistent."
        else:
            inv.final_status = "VERIFICATION_FAILED"
            if incident:
                incident.status = IncidentStatus.VERIFICATION_FAILED.value
                self.store.update_incident(incident)
            self.audit.record(
                AuditAction.INCIDENT_FAILED.value,
                resource_type="incident",
                resource_id=incident.incident_id if incident else "",
                investigation_id=inv.investigation_id,
                transaction_id=inv.transaction_id,
                run_id=run_id,
                detail={"reason": "VERIFICATION_FAILED", "message": node_input.message},
            )
            message = f"Verification failed - incident NOT resolved. {node_input.message}"

        self.store.update_investigation(inv)
        self.factory.create_investigation_report(inv.investigation_id, tool_context=ctx)
        self.audit.record(
            AuditAction.INVESTIGATION_COMPLETED.value,
            resource_type="investigation",
            resource_id=inv.investigation_id,
            investigation_id=inv.investigation_id,
            transaction_id=inv.transaction_id,
            run_id=run_id,
            detail={"final_status": inv.final_status},
        )
        return Event(message=message)

    def finalize_failed(self, ctx: Context) -> Event:
        """Terminal node for a failed remediation (routed, no node_input)."""
        inv = self._investigation(ctx)
        message = "Remediation execution failed"
        if inv:
            executed = inv.executed_action or {}
            result = executed.get("result") or {}
            message = result.get("message") or message
            inv.completed_at = utcnow()
            inv.status = InvestigationStatus.COMPLETED.value
            inv.final_status = "REMEDIATION_FAILED"
            inv.error = message
            self.store.update_investigation(inv)
            incident = self._incident(inv)
            if incident:
                incident.status = IncidentStatus.REMEDIATION_FAILED.value
                self.store.update_incident(incident)
            self.audit.record(
                AuditAction.INCIDENT_FAILED.value,
                resource_type="incident",
                resource_id=incident.incident_id if incident else "",
                investigation_id=inv.investigation_id,
                transaction_id=inv.transaction_id,
                run_id=getattr(ctx, "run_id", None),
                detail={"reason": "REMEDIATION_FAILED", "message": message},
            )
        return Event(message=f"Remediation failed - incident NOT resolved. {message}")

    def request_human_approval(self, ctx: Context) -> Event:
        inv = self._investigation(ctx)
        if inv:
            inv.completed_at = utcnow()
            inv.status = InvestigationStatus.HUMAN_APPROVAL_REQUIRED.value
            inv.final_status = "AWAITING_APPROVAL"
            inv.recommended_action = "SETTLEMENT_RETRY"
            self.store.update_investigation(inv)
            incident = self._incident(inv)
            if incident:
                incident.status = IncidentStatus.AWAITING_APPROVAL.value
                self.store.update_incident(incident)
            self.audit.record(
                AuditAction.HUMAN_APPROVAL_REQUESTED.value,
                resource_type="incident",
                resource_id=incident.incident_id if incident else "",
                investigation_id=inv.investigation_id,
                transaction_id=inv.transaction_id,
                run_id=getattr(ctx, "run_id", None),
                detail={"recommended_action": inv.recommended_action},
            )
        return Event(message="Human approval required before remediation can proceed.")

    def deny_remediation(self, ctx: Context) -> Event:
        inv = self._investigation(ctx)
        if inv:
            inv.completed_at = utcnow()
            inv.status = InvestigationStatus.COMPLETED.value
            inv.final_status = "DENIED"
            inv.recommended_action = "NONE"
            self.store.update_investigation(inv)
            incident = self._incident(inv)
            if incident:
                incident.status = IncidentStatus.DENIED.value
                self.store.update_incident(incident)
            self.audit.record(
                AuditAction.REMEDIATION_DENIED.value,
                resource_type="incident",
                resource_id=incident.incident_id if incident else "",
                investigation_id=inv.investigation_id,
                transaction_id=inv.transaction_id,
                run_id=getattr(ctx, "run_id", None),
            )
        return Event(message="Remediation denied by safety policy.")

    # ------------------------------------------------------------------
    # facts extraction
    # ------------------------------------------------------------------
    def _read_facts(self, tx_id: str) -> dict[str, Any]:
        """Read the fact sheet deterministically from the store."""
        tx = self.simulator.get_transaction(tx_id)
        ledger = self.simulator.get_ledger_entry(tx_id)
        settlement = self.simulator.get_settlement(tx_id)
        webhooks = self.simulator.get_webhook_events(tx_id)
        logs = self.simulator.search_logs(tx_id, limit=20)
        webhook_status = webhooks[0].status if webhooks else "UNKNOWN"
        return {
            "transaction_id": tx_id,
            "payment_status": tx.payment_status if tx else "UNKNOWN",
            "ledger_status": ledger.status if ledger else "UNKNOWN",
            "settlement_status": settlement.status if settlement else "UNKNOWN",
            "settlement_reason": settlement.failure_reason if settlement else None,
            "settlement_retryable": bool(settlement.retryable) if settlement else False,
            "settlement_retry_count": settlement.retry_count if settlement else 0,
            "webhook_status": webhook_status,
            "log_messages": [str(l.message) for l in logs],
        }

    # ------------------------------------------------------------------
    # assembly
    # ------------------------------------------------------------------
    def build(self) -> Workflow:
        from google.adk.workflow import FunctionNode

        # Pre-wrap function nodes ONCE so a function used in multiple edges
        # maps to a single node instance (graph validation requires it).
        load_incident = FunctionNode(func=self.load_incident, name="load_incident")
        correlate_evidence = FunctionNode(func=self.correlate_evidence, name="correlate_evidence")
        evaluate_policy = FunctionNode(func=self.evaluate_policy, name="evaluate_policy")
        decision_router = FunctionNode(func=self.decision_router, name="decision_router")
        execute_remediation = FunctionNode(func=self.execute_remediation, name="execute_remediation")
        execution_router = FunctionNode(func=self.execution_router, name="execution_router")
        verify_outcome = FunctionNode(func=self.verify_outcome, name="verify_outcome")
        finalize = FunctionNode(func=self.finalize, name="finalize")
        finalize_failed = FunctionNode(func=self.finalize_failed, name="finalize_failed")
        request_human_approval = FunctionNode(func=self.request_human_approval, name="request_human_approval")
        deny_remediation = FunctionNode(func=self.deny_remediation, name="deny_remediation")

        investigator = Agent(
            name="investigator",
            model=self._model("investigator"),
            instruction=INVESTIGATOR_INSTRUCTION,
            # Read-only investigation tools ONLY. Remediation and
            # verification tools are exercised by the deterministic
            # workflow stages (execute_remediation, verify_outcome,
            # finalize), never by the model - the LLM must not be able to
            # act before the safety policy has been evaluated.
            tools=[
                self.factory.get_transaction,
                self.factory.get_ledger_entry,
                self.factory.get_settlement,
                self.factory.get_webhook_events,
                self.factory.search_logs,
            ],
            input_schema=InvestigationContext,
            output_schema=InvestigationSummary,
        )
        analyzer = Agent(
            name="analyzer",
            model=self._model("analyzer"),
            instruction=ANALYZER_INSTRUCTION,
            input_schema=EvidenceCorrelation,
            output_schema=RootCauseAnalysis,
        )
        return Workflow(
            name="trace_workflow",
            description=(
                "Autonomous payment operations investigation: gather evidence, "
                "correlate, determine root cause, gate by safety policy, "
                "remediate, verify, resolve."
            ),
            state_schema=TraceState,
            edges=[
                (
                    "START",
                    load_incident,
                    investigator,
                    correlate_evidence,
                    analyzer,
                    evaluate_policy,
                    decision_router,
                ),
                (
                    decision_router,
                    {
                        PolicyDecision.APPROVED.value: execute_remediation,
                        PolicyDecision.HUMAN_APPROVAL_REQUIRED.value: request_human_approval,
                        PolicyDecision.DENIED.value: deny_remediation,
                    },
                ),
                (execute_remediation, execution_router),
                (
                    execution_router,
                    {"VERIFY": verify_outcome, "FAILED": finalize_failed},
                ),
                (verify_outcome, finalize),
            ],
        )
