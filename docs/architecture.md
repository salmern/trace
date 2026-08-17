# TRACE — Architecture

## Design principles

1. **Facts come from tools, never from the model.** Gemini reasons over
   evidence gathered by deterministic tools; the model is explicitly
   instructed not to invent facts and to cite supporting evidence.
2. **Safety and idempotency are code, not prompts.** The remediation safety
   policy and all idempotency guards are deterministic Python evaluated at
   execution time, recorded in the audit trail.
3. **State of record is Firestore.** The investigation record, incident,
   actions, events and audit log are the system of record; the ADK session is
   ephemeral and per-run.
4. **Provider interfaces everywhere.** The payment simulator implements the
   same interfaces a real payment stack would, so real integrations can be
   swapped in without touching agent code.

## Components

### Domain (`backend/app/domain`)
Pydantic models + enums shared by simulator, repositories, tools, agents, API
and dashboard. Single source of truth for data shapes.

### Repositories (`backend/app/repositories`)
`PaymentDataStore` (simulator state) and `TraceStore` (operations state), each
with an in-memory implementation (tests/local) and a Firestore implementation
(production). Tools/services/agents only depend on the interfaces.

### Simulator (`backend/app/services/simulator.py`)
A controlled payment operations simulator (no real money) behind a
`SettlementProvider` interface. Owns transactions, ledger entries,
settlements, webhook events and logs; implements capture, failure injection,
idempotent retries and verification semantics. Seeds `TX-847291..294`.

### Tools (`backend/app/tools/tools.py`)
Eleven ADK function tools (see README §8). Each validates input, never fakes
success, and records audit events. `retry_settlement` is the only mutating
tool and is policy-gated + record-before-execute.

### Safety policy (`backend/app/policies`)
Eight deterministic gates (README §11) producing APPROVED /
HUMAN_APPROVAL_REQUIRED / DENIED, with per-check detail persisted for the UI.

### Agent (`backend/app/agents`)
- `payloads.py` — typed inputs/outputs flowing between stages.
- `workflow.py` — the ADK 2 graph `Workflow` (nodes + routing edges; README §7).
  Two LLM agents: `investigator` (autonomous tool routing, output_schema =
  InvestigationSummary) and `analyzer` (root-cause synthesis over correlated
  facts, output_schema = RootCauseAnalysis). All other stages are deterministic
  function nodes that read/write the investigation record and audit log.
- `scripted_llm.py` — offline `BaseLlm` implementations that drive the *real*
  tools with a scripted plan (demo resilience + hermetic tests). Production
  uses Gemini (`gemini-3.5-flash` by default).
- `orchestrator.py` — builds the workflow, runs it per event with a fresh ADK
  session, records `agent_runs` (tool calls, event counts), and fails
  investigations cleanly on unexpected errors.

### Events (`backend/app/events`)
`EventHandler` pipeline: validate → dedup (events collection) → record →
incident → investigation → run workflow. Idempotent by event_id; crash-safe
redelivery.

### Event bus (`backend/app/services/event_bus.py`)
`LocalEventBus` (in-process) and `PubSubEventBus` (PublisherClient + optional
pull consumer). The Cloud Run deployment uses a **push** subscription; the
`/pubsub/push` endpoint authenticates via OIDC token or shared secret.

### API (`backend/app/api`)
FastAPI router: health, event publishing, incidents, investigations,
transactions, audit, dashboard summary, human-approval, Pub/Sub push. Bearer
token protection via `TRACE_API_KEY`. Serves the built dashboard from
`frontend/dist` when present (single Cloud Run service).

### Frontend (`frontend/src`)
React + TypeScript + Vite. Pages: Dashboard (live stats + demo trigger),
Investigations, Investigation detail (live timeline, evidence, root cause,
policy checks, remediation, verification, report, audit), Transactions
(state + investigate button + logs), Audit trail. Polls the API every 2s
while an investigation is running.

## Data flow (autonomous run)

```
Pub/Sub push / API publish
  → EventHandler.handle(event)          [validate + dedup + record]
  → Incident + Investigation created    [status RUNNING]
  → TraceOrchestrator.run_investigation [fresh ADK session, seeded state]
      → Workflow executes the graph (above)
  → Investigation COMPLETED + incident RESOLVED / AWAITING_APPROVAL /
    DENIED / REMEDIATION_FAILED / VERIFICATION_FAILED
  → Event marked processed
  → UI renders the live timeline from the investigation record
```

## Cost control

- Gemini Flash for routine reasoning; `TRACE_GEMINI_MODEL_COMPLEX` lets you
  escalate the analyzer to a stronger model without code changes.
- Only relevant evidence (tool results) is sent to the model; no database
  dumps. ADK's context management keeps prompts compact.
- Cloud Run: min instances 0 (scale-to-zero), max 2, 512 MiB, concurrency 80.
- Budget alerts recommended in the Billing console.
