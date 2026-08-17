# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Resilient model wrapper: Gemini with a deterministic fallback.

A live demo must never die because the model API rate-limited us or had a
transient 5xx. ``ResilientLlm`` wraps the configured Gemini model and, on
transient failures (429 quota / 5xx / network), seamlessly continues the
run with the deterministic scripted model - logging loudly so the operator
(and the audit trail via structured logs) sees what happened. The scripted
investigator resumes mid-plan (it counts prior tool results from the
conversation), so the workflow still completes with real evidence.

Non-transient errors (bad key, invalid model, malformed request) are
re-raised: those are configuration bugs that must surface, not be hidden.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator
from typing import Any, ClassVar

from google.adk.models import BaseLlm, Gemini, LlmCapabilities, LlmRequest, LlmResponse
from pydantic import PrivateAttr

from app.agents.scripted_llm import ScriptedAnalyzerLlm, ScriptedInvestigatorLlm

logger = logging.getLogger(__name__)

#: HTTP codes that mean "try again later" - never fall back on these.
_TRANSIENT_CODES = {429, 500, 502, 503, 504}


def _is_transient(exc: BaseException) -> bool:
    code = getattr(exc, "code", None)
    if code in _TRANSIENT_CODES:
        return True
    # ADK wraps 429 as _ResourceExhaustedError(ClientError); check nested.
    cause = getattr(exc, "__cause__", None) or getattr(exc, "reason", None)
    if cause is not None and cause is not exc:
        return _is_transient(cause)
    return False


class ResilientLlm(BaseLlm):
    """Delegates to Gemini; falls back to a scripted model on transient errors."""

    _role: str = PrivateAttr(default="")
    _primary: BaseLlm = PrivateAttr()
    _fallback: BaseLlm = PrivateAttr()
    _fell_back: bool = PrivateAttr(default=False)

    def __init__(self, model: str, role: str) -> None:
        super().__init__(model=model)
        self._role = role
        self._primary = Gemini(model=model)
        if role == "investigator":
            self._fallback = ScriptedInvestigatorLlm()
        else:
            self._fallback = ScriptedAnalyzerLlm()
        self._fell_back = False

    @property
    def capabilities(self) -> LlmCapabilities:
        """Report the wrapped model's capabilities, not a hardcoded value.

        Critical: on the Gemini Developer API (API key), Gemini reports
        ``output_schema_and_tools=False``, which makes ADK carry the output
        schema via the ``set_model_response`` tool instead of the
        ``response_schema`` config field - the latter is rejected by
        google-genai for schemas containing ``additionalProperties``. On
        Vertex AI it reports True and uses ``response_schema`` (supported
        there). Hardcoding True here broke the Developer API path.
        """
        return self._primary.capabilities

    async def generate_content_async(
        self,
        llm_request: LlmRequest,
        stream: bool = False,
    ) -> AsyncGenerator[LlmResponse, None]:
        if self._fell_back:
            async for response in self._fallback.generate_content_async(llm_request, stream=stream):
                yield response
            return
        try:
            async for response in self._primary.generate_content_async(llm_request, stream=stream):
                yield response
        except Exception as exc:  # noqa: BLE001 - decision below is explicit
            if not _is_transient(exc):
                raise
            self._fell_back = True
            logger.warning(
                "Gemini %s (%s agent) failed with a transient error (%s) - "
                "continuing with the deterministic scripted model for this run",
                self.model,
                self._role,
                exc,
            )
            async for response in self._fallback.generate_content_async(llm_request, stream=stream):
                yield response
