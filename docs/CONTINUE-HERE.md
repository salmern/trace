# TRACE — Continue Here (handoff)

> This file is the state of the project and the exact next steps, so work can
> resume in seconds after a gap. Read this first.

## Where we are

TRACE (Google "All Things Agentic" Hackathon, **Taskmaster** track) is built,
tested, committed, and pushed to GitHub. Local demo works end-to-end. The one
blocker is the **Google Cloud deployment** — waiting on the $150 GCP credit.

**Status:**

| Item | Status |
| --- | --- |
| GitHub repo (https://github.com/salmern/trace) | ✅ pushed |
| Local demo (dashboard + backend, offline) | ✅ works |
| Real Gemini mode (local) | ✅ works + resilient fallback |
| 62 pytest tests | ✅ green |
| Devpost copy | ✅ drafted (`docs/devpost-submission.md`) |
| One-page product pitch | ✅ drafted (`docs/pitch-one-pager.md`) |
| 4-min video script | ✅ rewritten read-aloud (`docs/demo.md`) |
| **Cloud Run deployment** | ⬜ **BLOCKED — waiting on credit** |
| **Demo video recorded** | ⬜ |
| **Devpost submitted** | ⬜ |

## Key facts to remember

- **Repo:** https://github.com/salmern/trace — branch `main`, latest commit
  `af8bbc5` ("Fix real-Gemini runs: JSON-safe output schema, tool isolation,
  resilient fallback").
- **Local run:**
  ```bash
  cd backend && ../.venv/bin/uvicorn app.main:app --port 8080   # API + dashboard
  cd frontend && npm run dev                                     # dev UI at :5173
  ```
  Dashboard: http://localhost:8080/ (after `npm run build`) or :5173 (dev).
- **Gemini mode:** `export GEMINI_API_KEY="<key>"` before starting uvicorn →
  startup line shows `model=gemini`. Without a key it runs `scripted` (offline,
  same workflow).
- **Tests:** `cd backend && ../.venv/bin/python -m pytest` (62, fully offline).
- **Demo trigger:** Dashboard → "Trigger demo incident (TX-847291)" →
  `payment.settlement_failed` → auto investigation → RESOLVED. TX-847292 →
  HUMAN_APPROVAL_REQUIRED (approve button). TX-847293 → DENIED.

## When the $150 credit lands — do this

### 1. Get a Gemini API key (if not already rotated)
https://aistudio.google.com/apikey — create a fresh key. **The old key was
pasted in chat; rotate it.**

### 2. Deploy (one command)
```bash
cd infrastructure/scripts
PROJECT_ID=trace-demo REGION=us-central1 GEMINI_API_KEY="<fresh-key>" ./setup.sh
```
The script: enables APIs, creates Firestore DB, Pub/Sub topic
`trace-payment-events` + push subscription (OIDC auth), Secret Manager secrets,
service account + IAM, builds the image (Cloud Build), deploys to Cloud Run
(min 0 / max 2, 512 MiB). It prints the service URL at the end.

### 3. Budget alert (guidelines require it)
Billing console → Budgets & alerts → create budget (~$10, alert at 50%/90%).

### 4. Verify the live deployment
```bash
curl https://<service-url>/api/health    # {"status":"ok",...}
# publish an event via the API (get key from Secret Manager):
gcloud secrets versions access latest --secret=api-key --project trace-demo
curl -X POST https://<service-url>/api/events \
  -H "Authorization: Bearer <api-key>" \
  -H "Content-Type: application/json" \
  -d '{"event_type":"payment.settlement_failed","transaction_id":"TX-847291"}'
```
Then open the service URL, trigger TX-847291 from the dashboard, watch it
resolve. **Screenshot the Cloud Console:** Cloud Run service, Pub/Sub topic +
subscription, Firestore collections, budget alert — these go in the Devpost
gallery and are the "proof it runs on Google Cloud."

### 5. Record the 4-minute video
Script: `docs/demo.md` (word-for-word narration, timed). Prefer the deployed
Cloud Run URL for the recording. Then upload to YouTube/Drive and paste the
link into the Devpost submission.

### 6. Submit
Fill the placeholders in `docs/devpost-submission.md` (hosted URL, video
link), upload screenshots from `docs/screenshots/` + the architecture diagram,
submit.

## Gotchas (learned the hard way)

- **uvicorn default port is 8000 — the dashboard expects 8080.** Always
  `--port 8080`.
- **Deep-link 404s** on :8080 were fixed (SPA fallback in `main.py`). Rebuild
  the frontend (`npm run build`) if you change UI code.
- **Gemini free tier: 20 req/day** on `gemini-3.5-flash`; each investigation
  costs ~10. TRACE now has a resilient fallback (quota/5xx → deterministic
  continuation, logged) so a live demo can't die on a rate limit — but budget
  the recording early in the day, before the cap resets.
- **The deployed system is what judges see.** Local works; the Cloud Run
  deployment is the 30% "Demo & Production Readiness" score — it's the
  highest-leverage remaining item.
- If `setup.sh` fails mid-way, re-run it — it is idempotent (safe to re-run).

## Ask the AI assistant to

- Walk through `setup.sh` output line by line if anything errors.
- Help capture and verify the Cloud Console screenshots.
- Tighten the video script or Devpost copy further.
- Do a final pre-submission checklist pass.
