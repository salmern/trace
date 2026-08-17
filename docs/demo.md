# TRACE — 4-minute demo script (Devpost video)

## Setup (30s)
1. Open the dashboard (Cloud Run URL or localhost:5173).
2. Click **Transactions** and point at `TX-847291`:
   Payment `SUCCESS` · Ledger `CAPTURED` · Settlement `FAILED` · Webhook `DELIVERED`.
3. Click **Audit trail** and note it is empty so far.

## Trigger (30s)
4. Back on **Dashboard**, click **"Trigger demo incident (TX-847291)"**.
   Narrate: *"In production this event arrives via Pub/Sub from the payment
   system — `payment.settlement_failed` — and TRACE starts automatically."*

## Autonomous investigation (60s)
5. The **Investigation detail** page streams the live timeline:
   INVESTIGATION_STARTED → TRANSACTION_RETRIEVED → LEDGER_CHECKED →
   SETTLEMENT_CHECKED → WEBHOOK_CHECKED → LOGS_ANALYZED.
6. Pause on the **Evidence** panel: five tool calls, real results —
   emphasize *"every fact was returned by a tool, none invented by the model."*

## Reasoning (30s)
7. Show the **Root cause** card: *"Settlement provider timeout"*, confidence
   95%, with the supporting evidence cited (settlement reason, payment
   SUCCESS, ledger CAPTURED, webhook DELIVERED, retryable).

## Action + safety (45s)
8. Show the **Safety policy** card: all 8 gates passed → APPROVED.
   Narrate the gates (SUCCESS payment, CAPTURED ledger, retryable, retries
   below max, fresh idempotency key, no prior remediation).
9. Show the **Remediation** card: `SETTLEMENT_RETRY` executed with
   idempotency key — *"recorded before execution, so redelivered events can
   never double-pay a settlement."*

## Verification + resolution (30s)
10. Show **Verification**: Settlement `SUCCESS`, Ledger `CONSISTENT`.
11. Incident flips to **RESOLVED**; show the generated **Investigation
    report** and the **Audit trail** page (full timeline, actor, detail).

## Bonus: safety demonstrated (30s)
12. Trigger `TX-847292` (insufficient funds): policy returns
    **HUMAN_APPROVAL_REQUIRED** — dashboard shows the approve button; click
    **Approve & execute**, watch it resolve with `actor=human` audit entries.
    Close with: *"TRACE acts autonomously when it is safe to, and hands
    control to a human exactly when it is not."*

## Close (15s)
13. Architecture diagram: Pub/Sub → Cloud Run → ADK workflow → Gemini →
    Firestore → dashboard. *"This isn't a chatbot — it's an autonomous
    payment operations worker."*
