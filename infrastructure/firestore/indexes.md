# Firestore indexes

TRACE's queries use single-field orderings only:

* `transactions.created_at` (DESC)
* `incidents.created_at` (DESC)
* `investigations.started_at` (DESC)
* `audit_logs.timestamp` (DESC)
* `events.received_at` (DESC)

plus equality filters on `transaction_id` / `event_type` / `investigation_id`
(webhook_events, payment_logs, actions, incidents, events). None of these
require composite indexes; the emulator and production Firestore handle
them automatically.

If you later add composite queries (e.g. filter incidents by status AND
sort by created_at at scale), create the matching composite index via:

    gcloud firestore indexes composite create \
      --collection-group=incidents \
      --field-config=field-path=status,order=ASCENDING \
      --field-config=field-path=created_at,order=DESCENDING \
      --project=$PROJECT_ID
