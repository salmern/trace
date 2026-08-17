# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Enumerations shared across TRACE.

All enums are ``str`` enums so they serialize cleanly to Firestore,
JSON tool outputs, and the React dashboard.
"""

from __future__ import annotations

from enum import Enum


class StrEnum(str, Enum):
    """String enum with a friendly ``str()`` representation."""

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


class PaymentStatus(StrEnum):
    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    REFUNDED = "REFUNDED"


class LedgerStatus(StrEnum):
    PENDING = "PENDING"
    CAPTURED = "CAPTURED"
    CONSISTENT = "CONSISTENT"
    INCONSISTENT = "INCONSISTENT"
    RELEASED = "RELEASED"


class SettlementStatus(StrEnum):
    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


class SettlementFailureReason(StrEnum):
    PROVIDER_TIMEOUT = "PROVIDER_TIMEOUT"
    INSUFFICIENT_FUNDS = "INSUFFICIENT_FUNDS"
    INVALID_ACCOUNT = "INVALID_ACCOUNT"
    PROVIDER_ERROR = "PROVIDER_ERROR"
    NETWORK_ERROR = "NETWORK_ERROR"
    UNKNOWN = "UNKNOWN"


class WebhookStatus(StrEnum):
    PENDING = "PENDING"
    DELIVERED = "DELIVERED"
    FAILED = "FAILED"


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARN = "WARN"
    ERROR = "ERROR"


class IncidentStatus(StrEnum):
    OPEN = "OPEN"
    INVESTIGATING = "INVESTIGATING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    REMEDIATING = "REMEDIATING"
    RESOLVED = "RESOLVED"
    REMEDIATION_FAILED = "REMEDIATION_FAILED"
    VERIFICATION_FAILED = "VERIFICATION_FAILED"
    DENIED = "DENIED"


class InvestigationStatus(StrEnum):
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    HUMAN_APPROVAL_REQUIRED = "HUMAN_APPROVAL_REQUIRED"


class PolicyDecision(StrEnum):
    APPROVED = "APPROVED"
    HUMAN_APPROVAL_REQUIRED = "HUMAN_APPROVAL_REQUIRED"
    DENIED = "DENIED"


class ActionType(StrEnum):
    SETTLEMENT_RETRY = "SETTLEMENT_RETRY"
    NONE = "NONE"


class ActionStatus(StrEnum):
    PENDING = "PENDING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class VerificationStatus(StrEnum):
    PASSED = "PASSED"
    FAILED = "FAILED"
    PENDING = "PENDING"


class AuditAction(StrEnum):
    """Every significant operation maps to one audit code (timeline)."""

    EVENT_RECEIVED = "EVENT_RECEIVED"
    EVENT_DUPLICATE = "EVENT_DUPLICATE"
    INVESTIGATION_STARTED = "INVESTIGATION_STARTED"
    TRANSACTION_RETRIEVED = "TRANSACTION_RETRIEVED"
    LEDGER_CHECKED = "LEDGER_CHECKED"
    SETTLEMENT_CHECKED = "SETTLEMENT_CHECKED"
    WEBHOOK_CHECKED = "WEBHOOK_CHECKED"
    LOGS_ANALYZED = "LOGS_ANALYZED"
    EVIDENCE_CORRELATED = "EVIDENCE_CORRELATED"
    ROOT_CAUSE_IDENTIFIED = "ROOT_CAUSE_IDENTIFIED"
    SAFETY_POLICY_EVALUATED = "SAFETY_POLICY_EVALUATED"
    REMEDIATION_STARTED = "REMEDIATION_STARTED"
    REMEDIATION_COMPLETED = "REMEDIATION_COMPLETED"
    REMEDIATION_FAILED = "REMEDIATION_FAILED"
    HUMAN_APPROVAL_REQUESTED = "HUMAN_APPROVAL_REQUESTED"
    REMEDIATION_DENIED = "REMEDIATION_DENIED"
    VERIFICATION_STARTED = "VERIFICATION_STARTED"
    VERIFICATION_COMPLETED = "VERIFICATION_COMPLETED"
    INCIDENT_RESOLVED = "INCIDENT_RESOLVED"
    INCIDENT_FAILED = "INCIDENT_FAILED"
    INVESTIGATION_COMPLETED = "INVESTIGATION_COMPLETED"
    REPORT_CREATED = "REPORT_CREATED"
    RUN_STARTED = "RUN_STARTED"
    RUN_COMPLETED = "RUN_COMPLETED"
    RUN_FAILED = "RUN_FAILED"
    ACTION_RECORDED = "ACTION_RECORDED"
    TOOL_ERROR = "TOOL_ERROR"


class EventType(StrEnum):
    PAYMENT_CAPTURED = "payment.captured"
    PAYMENT_FAILED = "payment.failed"
    SETTLEMENT_FAILED = "payment.settlement_failed"
    WEBHOOK_FAILED = "payment.webhook_failed"
    REFUND_COMPLETED = "payment.refunded"
    SETTLEMENT_RETRIED = "payment.settlement_retried"
