# TRACE — 4-minute demo video script (read-aloud)

Word-for-word narration; `[SHOW ...]` lines are stage directions for the
screen. Total: ~600 words ≈ 4 minutes at a natural pace. Record in one take,
screen-share the live dashboard (local is fine; Cloud Run is better — see
`docs/CONTINUE-HERE.md` for the deploy).

---

## 0:00 – 0:25 — Hook & problem

> "Payment operations is invisible, until it breaks. A customer's payment
> succeeds, but settlement fails — and someone has to chase it across six
> systems: the transaction service, the gateway, the ledger, settlement,
> webhooks, and logs. Each incident is twelve manual checks. Slow.
> Inconsistent. Barely documented."

[SHOW: dashboard with TX-847291: Payment SUCCESS · Ledger CAPTURED ·
Settlement FAILED · Webhook DELIVERED]

## 0:25 – 0:50 — What TRACE is

> "This is TRACE — an autonomous payment operations investigator. It doesn't
> chat about failures. It resolves them. When a payment incident event
> arrives, TRACE investigates, finds the root cause, fixes it when its safety
> policy allows, verifies the fix, and records everything. No human driving
> it."

[SHOW: the architecture diagram briefly — Pub/Sub → Cloud Run → ADK →
Gemini → Firestore]

## 0:50 – 1:20 — The trigger

> "Let's see it work. This is TX-847291 — payment succeeded, but settlement
> failed with a provider timeout. I'll trigger the incident from the
> dashboard. In production, this exact event arrives automatically through
> Google Pub/Sub — `payment.settlement_failed` — and TRACE starts on its own."

[SHOW: click "Trigger demo incident (TX-847291)"]

> "Watch the timeline. The investigation is running now."

## 1:20 – 2:00 — Autonomous investigation

> "TRACE decided what to investigate — and the Gemini-driven investigator
> agent chose which tools to call, in what order. It read the transaction.
> Checked the ledger. Checked the settlement record. Checked webhooks.
> Searched the logs. Five real tool calls — every fact on screen was returned
> by a tool. The model never invents data; it reasons over what the tools
> return."

[SHOW: Investigation detail — timeline streaming live, then the Evidence
panel with the five tool results]

## 2:00 – 2:30 — Root cause + safety policy

> "Now it correlates the evidence and states the root cause: settlement
> provider timeout, 95% confidence — with the supporting evidence cited right
> there. But before it can act, TRACE runs its safety policy: payment must be
> SUCCESS, ledger CAPTURED, settlement retryable, retries below the maximum,
> a fresh idempotency key available, and no prior remediation. Eight
> deterministic gates — and all eight pass. Approved."

[SHOW: Root cause card, then the Safety policy card with the 8 gates ✓]

## 2:30 – 3:00 — Action + verification

> "TRACE executes the settlement retry with an idempotency key — recorded
> before execution, so a redelivered event can never double-pay a settlement.
> Then it verifies: settlement successful. Ledger consistent. Only then does
> it resolve the incident — and generate the full investigation report and
> audit trail."

[SHOW: Remediation card with the retry + idempotency key, then Verification:
Settlement SUCCESS · Ledger CONSISTENT, incident flips to RESOLVED]

## 3:00 – 3:30 — Safety: when it says no

> "TRACE doesn't act blindly. Watch this one — TX-847292, insufficient funds.
> The policy says this is not safe to auto-retry, so TRACE escalates: human
> approval required. I'll approve it, and you'll see the audit trail record
> the human decision, separate from TRACE's autonomous ones. TRACE acts
> autonomously when it's safe to, and hands control to a human exactly when
> it isn't."

[SHOW: TX-847292 → HUMAN_APPROVAL_REQUIRED banner → click "Approve & execute"
→ resolves with actor=human audit entries]

## 3:30 – 4:00 — Close

> "TRACE is event-driven, self-routing, and verifies every action it takes —
> built on Google ADK, Gemini, Pub/Sub, Firestore, and Cloud Run. It's not a
> chatbot. It's an autonomous payment operations worker — the runbook,
> executed by an agent, with an audit trail for every step."

[SHOW: final RESOLVED state + audit trail; end card: project name, GitHub,
architecture diagram]

---

## Recording checklist

- [ ] Screen at 1080p, dashboard maximized, browser console hidden
- [ ] Do a dry run once to check timing; cut beats, not safety
- [ ] Pre-trigger nothing — the run itself is the demo (Gemini mode makes it
      visibly step-by-step; scripted mode resolves instantly, so pause narration
      if needed)
- [ ] If a rate limit hits mid-demo, TRACE's fallback continues — don't restart,
      just keep narrating
- [ ] Rotate the Gemini API key before recording (old one was shared in chat)
- [ ] Prefer the deployed Cloud Run URL for the recording (see
      `docs/CONTINUE-HERE.md`)
