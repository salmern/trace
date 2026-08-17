#!/usr/bin/env bash
# ============================================================================
# TRACE - one-shot Google Cloud provisioning
#
# Creates: Firestore DB, Pub/Sub topic + push subscription, Cloud Run service
# (single image: React dashboard + FastAPI/ADK backend), Secret Manager
# secrets, and IAM wiring for the runtime service account.
#
# Usage:
#   PROJECT_ID=my-project REGION=us-central1 ./setup.sh
#
# Prerequisites: gcloud CLI authenticated with a billing-enabled project,
# and a Gemini API key from https://aistudio.google.com/apikey
# ============================================================================
set -euo pipefail

PROJECT_ID="${PROJECT_ID:?Set PROJECT_ID, e.g. PROJECT_ID=my-project}"
REGION="${REGION:-us-central1}"
IMAGE="gcr.io/${PROJECT_ID}/trace:latest"
SERVICE="trace"
SA="trace-runtime@${PROJECT_ID}.iam.gserviceaccount.com"
TOPIC="trace-payment-events"
SUBSCRIPTION="trace-payment-events-sub"
GEMINI_API_KEY="${GEMINI_API_KEY:-}"

echo "==> Configuring project ${PROJECT_ID}"
gcloud config set project "${PROJECT_ID}"

echo "==> Enabling APIs"
gcloud services enable \
  run.googleapis.com \
  pubsub.googleapis.com \
  firestore.googleapis.com \
  secretmanager.googleapis.com \
  artifactregistry.googleapis.com \
  --project "${PROJECT_ID}"

echo "==> Firestore (native mode)"
if ! gcloud firestore databases list --project "${PROJECT_ID}" --format="value(name)" | grep -q "(default)"; then
  gcloud firestore databases create --location="${REGION}" --project "${PROJECT_ID}"
fi

echo "==> Secrets"
for SECRET in api-key push-secret gemini-api-key; do
  if ! gcloud secrets describe "${SECRET}" --project "${PROJECT_ID}" >/dev/null 2>&1; then
    printf 'secret-placeholder\n' | gcloud secrets create "${SECRET}" --data-file=- --project "${PROJECT_ID}" >/dev/null
  fi
done
if [ -n "${GEMINI_API_KEY}" ]; then
  printf '%s' "${GEMINI_API_KEY}" | gcloud secrets versions add gemini-api-key --data-file=- --project "${PROJECT_ID}" >/dev/null
  echo "   updated gemini-api-key from GEMINI_API_KEY"
fi
API_KEY=$(gcloud secrets versions access latest --secret=api-key --project "${PROJECT_ID}")
PUSH_SECRET=$(gcloud secrets versions access latest --secret=push-secret --project "${PROJECT_ID}")

echo "==> Runtime service account"
if ! gcloud iam service-accounts describe "${SA}" --project "${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud iam service-accounts create trace-runtime --display-name="TRACE runtime" --project "${PROJECT_ID}"
fi
gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member="serviceAccount:${SA}" \
  --role="roles/firestore.user" >/dev/null
gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member="serviceAccount:${SA}" \
  --role="roles/pubsub.publisher" >/dev/null
gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member="serviceAccount:${SA}" \
  --role="roles/pubsub.subscriber" >/dev/null

echo "==> Build & deploy Cloud Run (this takes a few minutes)"
gcloud builds submit --tag "${IMAGE}" --project "${PROJECT_ID}" .
gcloud run deploy "${SERVICE}" \
  --image "${IMAGE}" \
  --region "${REGION}" \
  --platform managed \
  --min-instances 0 \
  --max-instances 2 \
  --memory 512Mi \
  --cpu 1 \
  --concurrency 80 \
  --timeout 300 \
  --service-account "${SA}" \
  --set-env-vars \
    TRACE_STORAGE=firestore,\
TRACE_EVENT_BUS=pubsub,\
TRACE_GOOGLE_CLOUD_PROJECT="${PROJECT_ID}",\
TRACE_MODEL_MODE=auto,\
TRACE_GEMINI_MODEL=gemini-3.5-flash,\
TRACE_GEMINI_MODEL_COMPLEX=gemini-3.5-flash,\
TRACE_TOPIC="${TOPIC}",\
TRACE_SUBSCRIPTION="${SUBSCRIPTION}",\
TRACE_API_KEY="${API_KEY}",\
TRACE_PUSH_AUTH_SECRET="${PUSH_SECRET}" \
  --project "${PROJECT_ID}" \
  --allow-unauthenticated

SERVICE_URL=$(gcloud run services describe "${SERVICE}" --region "${REGION}" --format="value(status.url)" --project "${PROJECT_ID}")
echo "==> Service URL: ${SERVICE_URL}"

echo "==> Pub/Sub topic + push subscription"
gcloud pubsub topics create "${TOPIC}" --project "${PROJECT_ID}" 2>/dev/null || true
gcloud pubsub subscriptions create "${SUBSCRIPTION}" \
  --topic "${TOPIC}" \
  --push-endpoint "${SERVICE_URL}/pubsub/push" \
  --push-auth-service-account "${SA}" \
  --push-auth-token-audience "${SERVICE_URL}/" \
  --ack-deadline 60 \
  --message-retention-duration 1h \
  --project "${PROJECT_ID}" 2>/dev/null || true

echo ""
echo "==================== DONE ===================="
echo "Dashboard : ${SERVICE_URL}"
echo "Health    : ${SERVICE_URL}/api/health"
echo "Events    : publish via POST ${SERVICE_URL}/api/events"
echo "            (Authorization: Bearer ${API_KEY})"
echo ""
echo "Tip: configure a budget alert, then add a second subscription that"
echo "pulls, or point the existing one at a different service for scale tests."
