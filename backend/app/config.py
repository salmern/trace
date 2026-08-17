# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Central configuration for TRACE.

Every runtime concern is env-driven so the exact same image can run
locally (in-memory store, in-process event bus, scripted model) or on
Google Cloud Run (Firestore, Pub/Sub, Gemini) without code changes.

Environment variables use the ``TRACE_`` prefix, e.g. ``TRACE_STORAGE``.
"""

from __future__ import annotations

import os
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration. See .env.example for the full list."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_prefix="TRACE_",
        extra="ignore",
    )

    # --- Google Cloud / Gemini -------------------------------------------
    google_cloud_project: str = ""
    #: Gemini API key (Google AI Studio). ADK's Gemini connector also
    #: honors the standard GOOGLE_API_KEY / GEMINI_API_KEY env vars.
    google_api_key: str = ""
    #: Efficient model used for the investigation agent (tool routing).
    gemini_model: str = "gemini-3.5-flash"
    #: Model used for root-cause synthesis. Set to a stronger model
    #: (e.g. gemini-3.6-flash) if you want more capable reasoning here.
    gemini_model_complex: str = "gemini-3.5-flash"

    # --- Storage -----------------------------------------------------------
    #: memory | firestore
    storage: str = "memory"
    firestore_emulator_host: str = ""
    firestore_database: str = "(default)"

    # --- Event bus ----------------------------------------------------------
    #: local | pubsub
    event_bus: str = "local"
    topic: str = "trace-payment-events"
    subscription: str = "trace-payment-events-sub"
    pubsub_emulator_host: str = ""
    #: Optional shared-secret for the Pub/Sub push endpoint (X-Trace-Auth).
    push_auth_secret: str = ""

    # --- Agent --------------------------------------------------------------
    #: auto | gemini | scripted. auto -> Gemini when a key is present,
    #: otherwise a deterministic scripted model (demo/tests, no network).
    model_mode: str = "auto"
    max_retry_count: int = 3

    # --- API / UI ------------------------------------------------------------
    #: Optional bearer token protecting /api and publish endpoints.
    api_key: str = ""
    cors_origins: str = "*"

    # --- Runtime -------------------------------------------------------------
    log_level: str = "INFO"
    cloud_run_service_name: str = "trace"
    instance_max: int = 2

    # -------------------------------------------------------------------------
    @property
    def has_gemini_key(self) -> bool:
        return bool(
            self.google_api_key
            or os.environ.get("GOOGLE_API_KEY")
            or os.environ.get("GEMINI_API_KEY")
        )

    @property
    def effective_model_mode(self) -> str:
        if self.model_mode == "auto":
            return "gemini" if self.has_gemini_key else "scripted"
        return self.model_mode

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
