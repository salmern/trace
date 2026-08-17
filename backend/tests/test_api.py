# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Tests for the FastAPI surface (dashboard + events + push + auth)."""

from __future__ import annotations

import base64
import json

import pytest

from app.api.routes import build_router
from app.config import Settings
from app.container import Container
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from conftest import make_settings


@pytest.fixture
async def secured_client(container: Container, settings: Settings):
    secured = make_settings(api_key="sekrit")
    app = FastAPI()
    app.state.container = container
    app.include_router(build_router(secured))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


async def test_health(client):
    resp = await client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["model_mode"] == "scripted"


async def test_publish_event_and_investigation_detail(client, container):
    resp = await client.post(
        "/api/events",
        json={"event_type": "payment.settlement_failed", "transaction_id": "TX-847291", "event_id": "evt-api-1"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "processed"
    inv_id = body["investigation_id"]

    detail = await client.get(f"/api/investigations/{inv_id}")
    assert detail.status_code == 200
    data = detail.json()
    assert data["investigation"]["final_status"] == "RESOLVED"
    assert data["incident"]["status"] == "RESOLVED"
    assert len(data["investigation"]["timeline"]) >= 10
    assert len(data["actions"]) == 1
    assert data["transaction"]["transaction_id"] == "TX-847291"
    assert any(e["action"] == "INCIDENT_RESOLVED" for e in data["audit"])


async def test_publish_duplicate(client):
    payload = {"event_type": "payment.settlement_failed", "transaction_id": "TX-847291", "event_id": "evt-dup-api"}
    r1 = await client.post("/api/events", json=payload)
    assert r1.json()["status"] == "processed"
    r2 = await client.post("/api/events", json=payload)
    assert r2.json()["status"] == "duplicate"


async def test_publish_invalid_event(client):
    resp = await client.post("/api/events", json={"event_type": "payment.settlement_failed", "transaction_id": "TX-NOPE"})
    assert resp.status_code == 400


async def test_list_endpoints(client):
    assert (await client.get("/api/incidents")).status_code == 200
    assert (await client.get("/api/investigations")).status_code == 200
    tx = await client.get("/api/transactions")
    assert tx.status_code == 200
    assert any(t["transaction_id"] == "TX-847291" for t in tx.json()["transactions"])
    assert (await client.get("/api/audit")).status_code == 200


async def test_transaction_detail(client, container):
    resp = await client.get("/api/transactions/TX-847291")
    assert resp.status_code == 200
    data = resp.json()
    assert data["settlement"]["failure_reason"] == "PROVIDER_TIMEOUT"
    assert data["ledger_entry"]["status"] == "CAPTURED"
    assert len(data["webhook_events"]) >= 1
    assert len(data["logs"]) >= 1


async def test_dashboard_summary(client):
    await client.post("/api/events", json={"event_type": "payment.settlement_failed", "transaction_id": "TX-847291", "event_id": "evt-dash"})
    resp = await client.get("/api/dashboard/summary")
    data = resp.json()
    assert data["resolved_incidents"] >= 1
    assert data["autonomous_actions"] >= 2
    assert data["active_incidents"] >= 0


async def test_approval_flow_end_to_end(client, container):
    resp = await client.post("/api/events", json={"event_type": "payment.settlement_failed", "transaction_id": "TX-847292", "event_id": "evt-appr"})
    assert resp.json()["status"] == "processed"
    inc_id = resp.json()["incident_id"]
    assert container.store.get_incident(inc_id).status == "AWAITING_APPROVAL"

    approve = await client.post(f"/api/approvals/{inc_id}/approve", json={"note": "operator reviewed"})
    assert approve.status_code == 200
    assert approve.json()["final_status"] == "RESOLVED"
    assert container.simulator.get_settlement("TX-847292").status == "SUCCESS"
    assert container.store.get_incident(inc_id).status == "RESOLVED"

    # approving twice is rejected (no longer awaiting)
    again = await client.post(f"/api/approvals/{inc_id}/approve", json={"note": "again"})
    assert again.status_code == 409


def _push_body(event: dict) -> dict:
    return {
        "message": {
            "data": base64.b64encode(json.dumps(event).encode()).decode(),
            "messageId": "msg-1",
            "attributes": {"event_type": event["event_type"]},
        },
        "subscription": "projects/p/subscriptions/s",
    }


async def test_pubsub_push_endpoint(client):
    event = {"event_id": "evt-push-1", "event_type": "payment.settlement_failed", "transaction_id": "TX-847291", "source": "pubsub"}
    resp = await client.post("/pubsub/push", json=_push_body(event))
    assert resp.status_code == 200
    assert resp.json()["status"] == "processed"

    # duplicate push is acknowledged (no double remediation)
    resp2 = await client.post("/pubsub/push", json=_push_body(event))
    assert resp2.status_code == 200
    assert resp2.json()["status"] == "duplicate"


async def test_pubsub_push_invalid_payload(client):
    resp = await client.post("/pubsub/push", json={"message": {"data": base64.b64encode(b"not json").decode()}})
    assert resp.status_code == 400


async def test_api_key_required(secured_client):
    resp = await secured_client.get("/api/transactions")
    assert resp.status_code == 401
    resp = await secured_client.get("/api/transactions", headers={"Authorization": "Bearer sekrit"})
    assert resp.status_code == 200


async def test_health_is_open(secured_client):
    assert (await secured_client.get("/api/health")).status_code == 200


async def test_push_auth_secret(container, settings):
    secured = make_settings(push_auth_secret="push-secret")
    app = FastAPI()
    app.state.container = container
    app.include_router(build_router(secured))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        event = {"event_id": "evt-push-sec", "event_type": "payment.settlement_failed", "transaction_id": "TX-847291"}
        resp = await ac.post("/pubsub/push", json=_push_body(event))
        assert resp.status_code == 401
        resp = await ac.post(
            "/pubsub/push", json=_push_body(event), headers={"X-Trace-Auth": "push-secret"}
        )
        assert resp.status_code == 200
