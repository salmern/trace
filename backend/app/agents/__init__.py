# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Google ADK agents and the TRACE workflow.

A single ADK 2 graph workflow (deterministic code + Gemini reasoning):

    START -> load_incident -> investigator(LlmAgent) -> correlate_evidence
          -> analyzer(LlmAgent) -> evaluate_policy -> decision_router
          -> { APPROVED: execute_remediation -> execution_router
                -> { VERIFY: verify_outcome -> finalize
                   , FAILED: finalize_failed }
             , HUMAN_APPROVAL_REQUIRED: request_human_approval
             , DENIED: deny_remediation }

The investigator autonomously chooses which tools to call; every other
stage is deterministic so safety and idempotency are never left to the
model.
"""
