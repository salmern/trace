# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Helpers shared across the backend (ids, time, json)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any


def new_id(prefix: str) -> str:
    """Generate a short, readable unique id, e.g. ``inc-8f3a2c91``."""
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return utcnow().isoformat()


def dumps(data: Any) -> str:
    """JSON dump that tolerates datetimes and enums."""
    return json.dumps(data, default=_json_default)


def loads(text: str) -> Any:
    return json.loads(text)


def _json_default(obj: Any) -> Any:
    if isinstance(obj, datetime):
        return obj.isoformat()
    if hasattr(obj, "value"):  # StrEnum
        return obj.value
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")
