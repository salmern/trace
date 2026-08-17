# TRACE — Transaction Resolution & Autonomous Case Engine

**An autonomous, event-driven payment operations investigator.** Built for the
Google "All Things Agentic" Hackathon — **The Taskmaster** track (event-driven
workflow with autonomous routing).

TRACE doesn't chat about payment failures. It *resolves them*: when a payment
incident event arrives, TRACE independently investigates across the payment
stack, correlates evidence, determines the root cause, evaluates a
deterministic safety policy, **performs the remediation itself when policy
allows**, verifies the outcome, and records a complete audit trail — all
without a human driving it.

> Demo: `payment.settlement_failed` for `TX-847291` → TRACE autonomously
> retrieves the transaction, checks ledger/settlement/webhooks/logs, identifies
> *"Settlement provider timeout"*, approves the retry against its safety policy,
> executes it with an idempotency key, verifies settlement + ledger consistency,
> and marks the incident **RESOLVED**.

---

## 1. Problem

Payment operations teams manually investigate failed or inconsistent payments
across several systems: the transaction service, payment gateway, ledger,
settlement service, webhook delivery and infrastructure logs. A single incident
requires many manual checks — slow, error-prone, and unscalable.

## 2. Solution

TRACE turns that manual runbook into an **autonomous worker**:

1. Receives a payment incident event (Pub/Sub)
2. Identifies and retrieves the transaction
3. Autonomously decides which investigation tools to call (Gemini)
4. Gathers **facts from tools — never invents them**
5. Correlates evidence and determines the likely root cause
6. Evaluates a deterministic remediation safety policy
7. Executes remediation autonomously **when the policy approves**
8. Verifies the final state (settlement + ledger consistency)
9. Resolves the incident and persists a full audit trail + report

## 3. Why this is an agent (not a chatbot)

| Chatbot | TRACE |
| --- | --- |
| Explains problems | **Detects** problems from events |
| Suggests actions | **Executes** actions |
| Needs step-by-step prompting | **Autonomously routes** through an investigation workflow |
| No state | Full investigation state in Firestore |
| No consequences | Safety-policy-gated, idempotent, verified remediation |

The investigator agent **chooses which tools to call** based on the incident —
the workflow's graph provides the stage structure, while Gemini decides what to
investigate and how to interpret the evidence. Safety and idempotency are
deterministic code, never delegated to the model.

## 4. Taskmaster alignment

> *"An event-driven workflow with autonomous routing."*

* **Event-driven** — the primary trigger is a Pub/Sub message
  (`payment.settlement_failed`), not a chat message. The UI can trigger events
  for demo purposes, but nothing about TRACE requires a human in the loop.
* **Workflow** — a Google ADK 2 **graph workflow** (the ADK 2.0 flagship):
  deterministic stages + AI reasoning in one executable graph with explicit
  routing.
* **Autonomous routing** — the workflow routes itself:
  `decision_router` sends APPROVED incidents to remediation, others to human
  approval or denial; `execution_router` sends failed remediations to a failure
  state instead of falsely reporting success.

## 5. Architecture

```
            TRACE Web UI (React, served by Cloud Run)
                         │
                         ▼
   Payment Simulator ──► Google Pub/Sub ──► Cloud Run (FastAPI)
  (seeded, no real $)   trace-payment-events      │
                                                 ▼
                              Google ADK 2 graph workflow
   ┌───────────┬────────────────┬──────────────┬───────────────┐
   ▼           ▼                ▼              ▼               ▼
load_incident investigator  correlate      analyzer      evaluate_policy
(deterministic) (Gemini:      evidence      (Gemini:      (deterministic
                chooses tools)(deterministic)(root cause)   safety gates)
   └───────────┴────────────────┴──────────────┴───────────────┘
                              │ decision_router
        ┌─────────────────────┼───────────────────────┐
        ▼                     ▼                       ▼
 execute_remediation   request_human_approval    deny_remediation
        │
        ▼
 execution_router ── VERIFY ──► verify_outcome ──► finalize
        └── FAILED ──► finalize_failed (REMEDIATION_FAILED)
                              │
                              ▼
                     Firestore (state of record)
                              │
                              ▼
              Audit trail + investigation timeline → live UI
```

See [docs/architecture.md](docs/architecture.md) and
[docs/architecture.svg](docs/architecture.svg).

## 6. Technology stack

| Layer | Technology |
| --- | --- |
| Agent framework | **Google ADK 2** (graph `Workflow`, `Agent`, `Runner`) |
| Model | **Gemini 3.5 Flash** (`gemini-3.5-flash`, Gemini API) — configurable |
| Event backbone | **Google Pub/Sub** (topic `trace-payment-events`) |
| State | **Google Firestore** (11 collections) |
| Hosting | **Google Cloud Run** (min 0 / max 2 instances) |
| Backend | Python 3.12 + FastAPI |
| Frontend | React + TypeScript + Vite (professional ops dashboard) |
| Tests | pytest (57 tests, fully offline) |

## 7. Agent workflow

```
START → load_incident → investigator (Gemini, tool loop)
     → correlate_evidence → analyzer (Gemini, root cause)
     → evaluate_policy (deterministic) → decision_router
     → { APPROVED: execute_remediation → execution_router
            → { VERIFY: verify_outcome → finalize
               , FAILED: finalize_failed }
       , HUMAN_APPROVAL_REQUIRED: request_human_approval
       , DENIED: deny_remediation }
```

Every stage writes to the investigation record + audit log as it runs, so the
dashboard streams the live timeline (polled while `RUNNING`).

## 8. Tools (all real, audited, never fake)

`get_transaction`, `get_ledger_entry`, `get_settlement`, `get_webhook_events`,
`search_logs`, `get_incident`, `create_incident`, `update_incident`,
`retry_settlement`, `verify_transaction_state`, `create_investigation_report`.

* Typed signatures + docstrings → ADK derives the JSON schema.
* Every call validates inputs, returns `{status: success|error|blocked, …}`
  and records an audit event (`TRANSACTION_RETRIEVED`, `LEDGER_CHECKED`, …).
* `retry_settlement` re-evaluates the safety policy and **records the action
  before executing** (record-before-execute).

## 9. Event architecture & idempotency

Event schema:

```json
{
  "event_id": "evt-001",
  "event_type": "payment.settlement_failed",
  "transaction_id": "TX-847291",
  "timestamp": "2026-08-17T12:00:00Z",
  "source": "payment-simulator"
}
```

* **Event dedup** — the `events` collection is checked *before* any work;
  redelivered events return `duplicate` and are recorded as
  `EVENT_DUPLICATE`. Crash mid-run leaves the event unprocessed so it is
  re-run safely.
* **Remediation idempotency** — the retry idempotency key is derived from the
  **event_id** (stable across Pub/Sub redeliveries), the action is recorded
  **before** execution, and both prior-success and in-flight guards prevent a
  second execution. Duplicate events can never cause double remediation.

## 10. Firestore data model

Simulator-owned: `transactions`, `ledger_entries`, `settlements`,
`webhook_events`, `payment_logs`.

Operations-owned: `incidents`, `investigations` (with `timeline`, `evidence`,
`root_cause`, `confidence`, `policy_decision`, `executed_action`,
`verification`, `final_status`, `report`), `evidence`, `agent_runs`, `actions`,
`events` (dedup), `audit_logs`.

## 11. Safety model

Remediation is never blindly executed. A **deterministic** policy (code, not
LLM) gates every retry — all of these must pass for autonomous execution:

1. payment status is `SUCCESS`
2. ledger status is `CAPTURED`
3. settlement status is `FAILED`
4. settlement is retryable
5. retry count below configured maximum
6. failure reason is auto-retryable (`PROVIDER_TIMEOUT` / `NETWORK_ERROR`)
7. a fresh idempotency key is available
8. no prior successful remediation

Outcomes: **APPROVED** (autonomous execution) · **HUMAN_APPROVAL_REQUIRED**
(transient failure — dashboard shows an approve button; the human's explicit
approval is a separate, audited `actor=human` path) · **DENIED** (permanent
failure — e.g. retries exhausted).

## 12. Local development

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# defaults: in-memory store, in-process event bus, scripted model (no API key)
uvicorn app.main:app --port 8080          # API + (after build) dashboard

cd ../frontend
npm install
npm run dev                                # dashboard at :5173, proxies /api
```

No Google Cloud account, no API keys, no network needed. With
`TRACE_GOOGLE_API_KEY` (or `GOOGLE_API_KEY`) set and `TRACE_MODEL_MODE=auto`,
the same code uses **Gemini** instead of the scripted model.

Run tests (offline):

```bash
cd backend && python -m pytest
```

## 12b. Troubleshooting

* **"Failed to load dashboard — Cannot reach the TRACE backend"** — the backend
  isn't on port 8080. Start it with `uvicorn app.main:app --port 8080`
  (uvicorn's default port is 8000, which the dashboard does not use) and keep
  the terminal open.
* **404 "failed to load page" on refresh / deep links** — older backend builds
  had no SPA fallback. Rebuild the dashboard (`cd frontend && npm run build`),
  restart the backend, and refresh. Direct URLs now render correctly.
* **Port 8080 or 5173 already in use** — another process holds the port; stop it
  or run the backend with a different port and set the Vite proxy target in
  `frontend/vite.config.ts` to match.
* **Dashboard shows a stale build on :8080** — the served build only updates
  after `npm run build`. During development prefer `npm run dev` (port 5173),
  which hot-reloads.

## 13. Google Cloud setup

```bash
cd infrastructure/scripts
PROJECT_ID=your-project REGION=us-central1 GEMINI_API_KEY=... ./setup.sh
```

The script enables APIs, creates the Firestore database, Pub/Sub topic +
push subscription (push → your Cloud Run URL with OIDC auth), Secret Manager
secrets, the runtime service account + IAM, builds the image with Cloud Build,
and deploys to Cloud Run (min 0, max 2, 512 MiB). The same image serves the
React dashboard and the API.

## 14. Environment variables

See [backend/.env.example](backend/.env.example) — everything is `TRACE_`-
prefixed and optional for local dev: `TRACE_STORAGE` (memory/firestore),
`TRACE_EVENT_BUS` (local/pubsub), `TRACE_MODEL_MODE` (auto/gemini/scripted),
`TRACE_GEMINI_MODEL`, `TRACE_GEMINI_MODEL_COMPLEX`, `TRACE_MAX_RETRY_COUNT`,
`TRACE_API_KEY`, `TRACE_PUSH_AUTH_SECRET`, `TRACE_FIRESTORE_EMULATOR_HOST`,
`TRACE_PUBSUB_EMULATOR_HOST`.

## 15. Deployment

* Single image: `backend/Dockerfile` (Node stage builds the dashboard, Python
  stage runs FastAPI + ADK and serves `frontend/dist`).
* `infrastructure/cloudrun/service.yaml` — Cloud Run manifest (min 0 / max 2).
* Budget alerts: configure via the Billing console (recommended ~$5-10/day cap
  for the hackathon); scale-to-zero keeps idle cost at zero.

## 16. Testing

57 tests, all offline (scripted model + in-memory store): simulator behavior,
every tool contract, safety policy branches, idempotency (duplicate events,
same-key retries, second-event-after-resolution), the complete E2E pipeline
(`payment.settlement_failed → RESOLVED`), failed remediation
(`REMEDIATION_FAILED`, never falsely resolved), verification failure
(`VERIFICATION_FAILED`), human-approval flow, API + Pub/Sub push endpoints +
auth. Run with `cd backend && python -m pytest`.

## 17. Demo scenario (primary)

| Step | State |
| --- | --- |
| Initial | Payment `SUCCESS` · Ledger `CAPTURED` · Settlement `FAILED (PROVIDER_TIMEOUT)` · Webhook `DELIVERED` · retries `0` · retryable `true` · idempotency key `available` |
| Event | `payment.settlement_failed` for `TX-847291` |
| Investigation | 5 tool calls (transaction, ledger, settlement, webhooks, logs) |
| Root cause | *Settlement provider timeout* (confidence 0.95) |
| Policy | APPROVED (all 8 gates pass) |
| Action | `retry_settlement` with idempotency key `retry-TX-847291-<event>` |
| Verification | Settlement `SUCCESS` → ledger `CONSISTENT` |
| Final | Incident `RESOLVED` · investigation report + full audit trail |

Two more seeded scenarios: `TX-847292` (insufficient funds) →
`HUMAN_APPROVAL_REQUIRED` with the dashboard approve flow; `TX-847293`
(retries exhausted) → `DENIED`.

## 18. Screenshots & video

- Add screenshots to `docs/screenshots/` for the Devpost submission.
- 4-minute demo script: see [docs/demo.md](docs/demo.md).

## 19. Architecture diagram

[docs/architecture.svg](docs/architecture.svg) (also
[docs/architecture.mmd](docs/architecture.mmd) — Mermaid source).

## 20. Limitations

* Simulated payment stack — no real money, no real providers (provider
  interface ready for real integrations).
* Single-region, single-service; Firestore queries assume demo scale.
* The scripted model (offline) is deterministic by design; production uses
  Gemini. Gemini behavior is prompt + output-schema constrained.
* Human-approval flow resolves immediately on approval; a full async
  approval queue is future work.

## 21. Future roadmap

- Real provider adapters (Stripe/Adyen) behind the provider interfaces
- Vertex AI (vs Gemini API) + model routing by incident severity
- Streaming timeline (WebSocket/SSE) instead of polling
- Approval queue + Slack/SMS notifications
- Anomaly detection on top of the audit store
- PagerDuty-style escalation and SLO dashboards
