# Devpost Submission — TRACE

Paste-ready copy for the Google "All Things Agentic" Hackathon
(**The Taskmaster** track). Fill in the bracketed `[ ]` placeholders before
submitting.

---

## Project name

TRACE — Transaction Resolution & Autonomous Case Engine

## Tagline (elevator pitch)

TRACE is an autonomous payment operations investigator: when a payment
incident event arrives, it investigates across the payment stack, finds the
root cause, performs the remediation itself when its safety policy allows,
verifies the fix, and leaves a complete audit trail — no human driving it.

## Description (long-form)

**The problem.** Payment operations teams manually investigate failed or
inconsistent payments across several systems — transaction service, payment
gateway, ledger, settlement service, webhook delivery, and infrastructure
logs. A single incident means many manual checks: slow, inconsistent between
analysts, and barely documented. It doesn't scale, and it burns hours on
mechanical work.

**The solution.** TRACE turns that manual runbook into an autonomous worker.
It is event-driven (a Pub/Sub message — not a chat message — starts the
work), routes itself through a Google ADK 2 graph workflow, and performs
*actions* rather than suggestions.

The primary demo, `payment.settlement_failed` for `TX-847291`:

1. TRACE receives the event and starts an investigation.
2. A Gemini-driven investigator agent autonomously chooses which tools to
   call: `get_transaction`, `get_ledger_entry`, `get_settlement`,
   `get_webhook_events`, `search_logs`.
3. Evidence is correlated deterministically from the *tool results* — facts
   come from tools, never invented by the model.
4. The analyzer reasons over the evidence and states the root cause:
   *Settlement provider timeout* (95% confidence).
5. A deterministic 8-gate safety policy evaluates the retry: payment SUCCESS,
   ledger CAPTURED, settlement retryable, retries under max, idempotency key
   available — **APPROVED**.
6. TRACE executes the settlement retry with an idempotency key, then
   *verifies* settlement SUCCESS and ledger CONSISTENT before closing.
7. The incident is RESOLVED with a human-readable report and a full audit
   trail, streamed live to the dashboard.

**Why this is an agent, not a chatbot.** A chatbot explains problems and
suggests actions; TRACE detects problems from events, decides which
investigation steps are necessary (Gemini chooses the tools, in what order),
executes remediation when policy allows, and verifies the result. It has real
state (Firestore), real consequences (state-mutating retry), and real
guardrails (idempotency, safety policy, failure honesty — it reports
`REMEDIATION_FAILED` / `VERIFICATION_FAILED` rather than falsely claiming
success).

**How Google technologies are used.**

| Layer | Technology |
| --- | --- |
| Agent framework | **Google ADK 2** — graph `Workflow` with autonomous routing |
| Model | **Gemini 3.5 Flash** (`gemini-3.5-flash`, Gemini API) — tool routing + root-cause reasoning; resilient fallback keeps demos alive through quota/5xx |
| Event backbone | **Google Pub/Sub** — `trace-payment-events` topic, push subscription → Cloud Run |
| State | **Google Firestore** — 11 collections (transactions, incidents, investigations, audit_logs, …) |
| Hosting | **Google Cloud Run** — min 0 / max 2 instances, scale-to-zero |
| Frontend | React + TypeScript ops dashboard, served by the same Cloud Run image |

**How the workflow is autonomous.** The ADK graph routes itself: the
`decision_router` sends policy-APPROVED incidents to remediation, others to
human approval or denial; the `execution_router` routes failed remediations to
a failure state instead of falsely reporting success. No human steers the
investigation — the agent determines the steps.

**How safety is handled.** Remediation is never blindly executed. A
deterministic policy (code, not the LLM) gates every retry on 8 conditions;
if any fail, TRACE returns `HUMAN_APPROVAL_REQUIRED` (the dashboard shows an
explicit, audited approve action) or `DENIED`. The investigator agent is
restricted to read-only tools — the model can look, but only the
deterministic workflow stages can act. Idempotency: events are deduplicated
by `event_id` before any work, and the retry key is derived from the event so
duplicate deliveries can never double-remediate.

**How the action is verified.** TRACE never marks an incident resolved on
faith: after remediation it re-reads the live state and confirms settlement
SUCCESS and ledger CONSISTENT. If the provider stays down or the ledger is
inconsistent, the incident ends `REMEDIATION_FAILED` / `VERIFICATION_FAILED`
— verified by tests, not just claims.

## Built with (tags)

Google ADK · Gemini API · Google Cloud Run · Google Pub/Sub · Google
Firestore · Python · FastAPI · React · TypeScript · pytest

## Link to project (hosted)

[Cloud Run service URL — e.g. https://trace-xxxx-uc.a.run.app] *(deploy with
`infrastructure/scripts/setup.sh`; local demo: `uvicorn app.main:app
--port 8080` + `npm run dev`)*

## GitHub repository

https://github.com/salmern/trace

## Architecture diagram

`docs/architecture.svg` (Mermaid source: `docs/architecture.mmd`) — see the
README's architecture section for the annotated ASCII version.

## Demo video

[Link to 4-minute video] — script: `docs/demo.md`. Covers: problem → live
trigger → autonomous investigation (tool calls visible) → root cause →
safety policy → retry → verification → RESOLVED, plus the
human-approval and denied scenarios.

## Testing instructions

From the repo root:

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m pytest          # 57 tests, fully offline (no API keys, no network)
```

Then run the live demo:

```bash
uvicorn app.main:app --port 8080    # API + dashboard
# open http://localhost:8080, click "Trigger demo incident (TX-847291)"
```

With a Gemini API key (`export GEMINI_API_KEY=...`), the same workflow runs
with real Gemini reasoning instead of the offline scripted model.

## Project gallery / screenshots

`docs/screenshots/` — dashboard, investigations, investigation detail
(timeline + evidence + policy + verification), transactions, audit trail.

---

## Submission checklist

- [ ] Fill in hosted URL after Cloud Run deploy
- [ ] Upload screenshots from `docs/screenshots/`
- [ ] Upload architecture diagram (`docs/architecture.svg` or PNG)
- [ ] Link demo video (record per `docs/demo.md`)
- [ ] Confirm GitHub repo is public: https://github.com/salmern/trace
- [ ] Rotate the Gemini API key used during development before recording
