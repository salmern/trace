# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Runs the TRACE workflow for an incident event.

One fresh ADK session per run keeps runs isolated. The AgentRun record
captures tool calls and event counts for observability; the workflow
itself writes the investigation + audit records as it progresses.
"""

from __future__ import annotations

import json
from typing import Any

from google.adk import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from app.agents.workflow import TraceWorkflowBuilder, USER
from app.config import Settings
from app.domain.enums import AuditAction, InvestigationStatus
from app.domain.models import AgentRun, PaymentEvent
from app.repositories.base import TraceStore
from app.services.audit import AuditService
from app.utils import new_id, utcnow


class TraceOrchestrator:
    def __init__(
        self,
        builder: TraceWorkflowBuilder,
        store: TraceStore,
        audit: AuditService,
        settings: Settings,
    ) -> None:
        self.builder = builder
        self.store = store
        self.audit = audit
        self.settings = settings
        self.app_name = "trace"
        self.workflow = builder.build()
        self._session_service = InMemorySessionService()
        self._runner = Runner(
            agent=self.workflow,
            app_name=self.app_name,
            session_service=self._session_service,
        )

    async def run_investigation(
        self,
        event: PaymentEvent,
        investigation_id: str,
        incident_id: str,
    ) -> AgentRun:
        session_id = new_id("sess")
        self._session_service.create_session_sync(
            app_name=self.app_name, user_id=USER, session_id=session_id
        )

        run = AgentRun(run_id=new_id("run"), investigation_id=investigation_id)
        self.store.create_run(run)
        self.audit.record(
            AuditAction.RUN_STARTED.value,
            resource_type="agent_run",
            resource_id=run.run_id,
            investigation_id=investigation_id,
            transaction_id=event.transaction_id,
            run_id=run.run_id,
            detail={"event_id": event.event_id},
        )

        state_delta: dict[str, Any] = {
            "investigation_id": investigation_id,
            "incident_id": incident_id,
            "transaction_id": event.transaction_id,
            "event_type": event.event_type,
            "event_id": event.event_id,
        }
        payload = event.model_dump(mode="json")
        payload["investigation_id"] = investigation_id
        payload["incident_id"] = incident_id
        new_message = types.Content(
            role="user",
            parts=[types.Part(text=json.dumps(payload))],
        )

        try:
            async for ev in self._runner.run_async(
                user_id=USER,
                session_id=session_id,
                new_message=new_message,
                state_delta=state_delta,
            ):
                run.events_count += 1
                function_calls = ev.get_function_calls() if hasattr(ev, "get_function_calls") else None
                if function_calls:
                    for fc in function_calls:
                        run.tool_calls.append(
                            {"name": fc.name, "args": dict(fc.args or {})}
                        )
                self.store.update_run(run)
            run.status = "COMPLETED"
        except Exception as exc:  # noqa: BLE001 - any failure must be recorded
            run.status = "FAILED"
            run.error = str(exc)
            inv = self.store.get_investigation(investigation_id)
            if inv:
                inv.status = InvestigationStatus.FAILED.value
                inv.error = str(exc)
                inv.completed_at = utcnow()
                self.store.update_investigation(inv)
            self.audit.record(
                AuditAction.RUN_FAILED.value,
                resource_type="agent_run",
                resource_id=run.run_id,
                investigation_id=investigation_id,
                transaction_id=event.transaction_id,
                run_id=run.run_id,
                detail={"error": str(exc)},
            )

        run.finished_at = utcnow()
        self.store.update_run(run)
        self.audit.record(
            AuditAction.RUN_COMPLETED.value,
            resource_type="agent_run",
            resource_id=run.run_id,
            investigation_id=investigation_id,
            transaction_id=event.transaction_id,
            run_id=run.run_id,
            detail={"status": run.status, "tool_calls": len(run.tool_calls), "events": run.events_count},
        )
        return run
