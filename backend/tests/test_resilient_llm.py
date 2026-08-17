# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Tests for the ResilientLlm wrapper (Gemini + deterministic fallback)."""

from __future__ import annotations

import pytest

from app.agents.resilient_llm import ResilientLlm, _is_transient


class _FakeError(Exception):
    def __init__(self, code: int | None) -> None:
        super().__init__(f"fake error code={code}")
        self.code = code


@pytest.mark.parametrize(
    "code,expected",
    [
        (429, True),
        (500, True),
        (502, True),
        (503, True),
        (504, True),
        (400, False),
        (403, False),
        (404, False),
        (None, False),
    ],
)
def test_is_transient(code, expected):
    assert _is_transient(_FakeError(code)) is expected


def test_is_transient_follows_cause_chain():
    # ADK wraps 429 in its own error; the wrapper must look at __cause__.
    inner = _FakeError(429)
    outer = RuntimeError("wrapped")
    outer.__cause__ = inner
    assert _is_transient(outer) is True


def test_capabilities_delegated_not_hardcoded():
    """Must report the wrapped Gemini's capabilities (False on Developer
    API), because hardcoding output_schema_and_tools=True breaks the
    Developer API path (response_schema + additionalProperties rejection)."""
    llm = ResilientLlm(model="gemini-3.5-flash", role="investigator")
    caps = llm.capabilities
    # The wrapped Gemini on the Developer API reports False; whatever the
    # value, it must equal the wrapped model's report, not a constant True.
    assert caps.output_schema_and_tools == llm._primary.capabilities.output_schema_and_tools
