# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Lightweight API protection.

* ``TRACE_API_KEY`` - bearer token required on /api/* (except health).
* ``TRACE_PUSH_AUTH_SECRET`` - shared secret (X-Trace-Auth header) on the
  Pub/Sub push endpoint. When both are unset (local demo), endpoints are
  open - never deploy to the public internet without setting them.

The push endpoint also supports Google-signed OIDC tokens when
``TRACE_VERIFY_PUBSUB_TOKEN=true`` (see verify_oidc_token).
"""

from __future__ import annotations

import base64
import json
import os
from typing import Any, Optional

from fastapi import Header, HTTPException, Request

from app.config import Settings


def _unauthorized(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(status_code=401, detail=detail)


def require_api_key(settings: Settings) -> Any:
    """Returns a FastAPI dependency that enforces the bearer token."""

    def dependency(authorization: Optional[str] = Header(default=None)) -> None:
        if not settings.api_key:
            return
        expected = f"Bearer {settings.api_key}"
        if authorization != expected:
            raise _unauthorized("Invalid or missing API key")

    return dependency


async def verify_push_request(request: Request, settings: Settings) -> None:
    """Validates the Pub/Sub push request (secret header or OIDC token)."""
    if settings.push_auth_secret:
        secret = request.headers.get("X-Trace-Auth", "")
        if secret != settings.push_auth_secret:
            raise _unauthorized("Invalid push auth secret")
        return
    if os.environ.get("TRACE_VERIFY_PUBSUB_TOKEN") == "true" and settings.google_cloud_project:
        token = request.headers.get("Authorization", "").removeprefix("Bearer ")
        audience = os.environ.get("TRACE_PUSH_AUDIENCE", "")
        if not _verify_oidc(token, audience):
            raise _unauthorized("Invalid Pub/Sub OIDC token")
        return
    # No auth configured - open (local emulator mode).


def _verify_oidc(token: str, audience: str = "") -> bool:
    """Verifies a Google-issued OIDC id_token (Pub/Sub push).

    When ``audience`` is set (your Cloud Run service URL) it is enforced;
    otherwise any Google-issued token from accounts.google.com is accepted
    (documented as acceptable for the demo - enforce the audience in
    production).
    """
    try:
        from google.auth import jwt

        kwargs = {"certs_url": "https://www.googleapis.com/oauth2/v1/certs"}
        if audience:
            kwargs["audience"] = audience
        claims = jwt.decode(token, **kwargs)
        if claims.get("iss") not in ("https://accounts.google.com", "accounts.google.com"):
            return False
        if claims.get("email_verified") is False:
            return False
        return True
    except Exception:  # noqa: BLE001
        return False


def parse_push_message(body: dict[str, Any]) -> dict[str, Any]:
    """Extracts the JSON payload from a Pub/Sub push request body."""
    message = body.get("message") or {}
    data_b64 = message.get("data") or ""
    try:
        data = json.loads(base64.b64decode(data_b64).decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"Invalid push message data: {exc}") from exc
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="Push message data must be a JSON object")
    return data
