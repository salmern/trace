# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Deterministic, offline stand-ins for Gemini used in ``scripted`` mode.

These implement ADK's ``BaseLlm`` interface and drive the *real* tools:
the investigator script calls the same get_*/search_logs tools the LLM
would, collects the actual tool results, and emits a summary built from
them - no facts are invented. This keeps the whole workflow runnable
without API keys (demo resilience, hermetic tests) while Gemini remains
the default model in production.
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncGenerator
from typing import Any, ClassVar, Optional

from google.adk.models import BaseLlm, LlmCapabilities, LlmRequest, LlmResponse
from google.genai import types

from app.services.analysis import CorrelatedFacts, derive_root_cause

_TX_RE = re.compile(r"TX-[A-Z0-9_-]+")


def _find_tx_id(contents: list[types.Content]) -> str:
    for content in contents:
        for part in content.parts or []:
            if part.text:
                match = _TX_RE.search(part.text)
                if match:
                    return match.group(0)
    return "TX-UNKNOWN"


def _find_last_user_text(contents: list[types.Content]) -> str:
    for content in reversed(contents):
        if content.role == "user":
            text = "".join(p.text for p in (content.parts or []) if p.text)
            if text:
                return text
    return ""


def _collect_function_responses(contents: list[types.Content]) -> dict[str, dict[str, Any]]:
    """Returns {tool_name: response_dict} from prior tool results."""
    collected: dict[str, dict[str, Any]] = {}
    for content in contents:
        for part in content.parts or []:
            fr = part.function_response
            if fr is not None and fr.name:
                collected[fr.name] = dict(fr.response or {})
    return collected


def _text_response(text: str) -> LlmResponse:
    return LlmResponse(
        content=types.Content(
            role="model",
            parts=[types.Part(text=text)],
        ),
        turn_complete=True,
    )


def _tool_call_response(name: str, args: dict[str, Any]) -> LlmResponse:
    return LlmResponse(
        content=types.Content(
            role="model",
            parts=[
                types.Part(
                    function_call=types.FunctionCall(name=name, args=args),
                )
            ],
        ),
        turn_complete=True,
    )


class _ScriptedLlm(BaseLlm):
    capabilities: ClassVar[LlmCapabilities] = LlmCapabilities(output_schema_and_tools=True)

    def __init__(self, model: str = "scripted") -> None:
        super().__init__(model=model)

    async def generate_content_async(
        self,
        llm_request: LlmRequest,
        stream: bool = False,
    ) -> AsyncGenerator[LlmResponse, None]:
        response = self._respond(llm_request)
        if stream:
            yield response.model_copy(update={"partial": True})
            yield response.model_copy(update={"partial": False})
        else:
            yield response

    def _respond(self, llm_request: LlmRequest) -> LlmResponse:  # pragma: no cover - overridden
        raise NotImplementedError


class ScriptedInvestigatorLlm(_ScriptedLlm):
    """Scripts the investigation tool loop against the real tools."""

    INVESTIGATION_PLAN: ClassVar[list[str]] = [
        "get_transaction",
        "get_ledger_entry",
        "get_settlement",
        "get_webhook_events",
        "search_logs",
    ]

    def _respond(self, llm_request: LlmRequest) -> LlmResponse:
        responses = _collect_function_responses(llm_request.contents)
        tx_id = _find_tx_id(llm_request.contents)
        step = len(responses)
        if step < len(self.INVESTIGATION_PLAN):
            tool = self.INVESTIGATION_PLAN[step]
            args: dict[str, Any] = {"transaction_id": tx_id}
            if tool == "search_logs":
                args = {"transaction_id": tx_id, "limit": 20}
            return _tool_call_response(tool, args)

        summary = self._build_summary(responses, tx_id)
        return _text_response(json.dumps(summary))

    @staticmethod
    def _build_summary(responses: dict[str, dict[str, Any]], tx_id: str) -> dict[str, Any]:
        items = []
        for tool, data in responses.items():
            summary = _summarize(tool, data)
            items.append(
                {
                    "step": f"step-{len(items) + 1}",
                    "tool": tool,
                    "transaction_id": tx_id,
                    "summary": summary,
                    "data": data,
                }
            )
        return {
            "transaction_id": tx_id,
            "evidence": items,
            "tools_used": list(responses.keys()),
            "notes": "Evidence collected via scripted investigation (offline mode)",
        }


class ScriptedAnalyzerLlm(_ScriptedLlm):
    """Derives the root cause deterministically from the correlated facts."""

    def _respond(self, llm_request: LlmRequest) -> LlmResponse:
        text = _find_last_user_text(llm_request.contents)
        facts = CorrelatedFacts(**json.loads(text))
        result = derive_root_cause(facts)
        payload = {
            "transaction_id": facts.transaction_id,
            "root_cause": result.root_cause,
            "root_cause_code": result.root_cause_code,
            "confidence": result.confidence,
            "reasoning": result.reasoning,
            "supporting_evidence": result.supporting_evidence,
        }
        return _text_response(json.dumps(payload))


def _summarize(tool: str, data: dict[str, Any]) -> str:
    if tool == "get_transaction":
        tx = data.get("transaction") or {}
        return f"Payment {tx.get('payment_status')} for {tx.get('amount')} {tx.get('currency')}"
    if tool == "get_ledger_entry":
        entry = data.get("ledger_entry") or {}
        return f"Ledger status {entry.get('status')} (captured {entry.get('captured_amount')})"
    if tool == "get_settlement":
        s = data.get("settlement") or {}
        return (
            f"Settlement {s.get('status')} reason={s.get('failure_reason')} "
            f"retryable={s.get('retryable')} retries={s.get('retry_count')}"
        )
    if tool == "get_webhook_events":
        return f"{data.get('count', 0)} webhook event(s)"
    if tool == "search_logs":
        return f"{data.get('count', 0)} log line(s) analysed"
    return f"{tool} -> {json.dumps(data)[:120]}"
