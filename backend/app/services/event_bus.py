# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Event bus abstraction.

* ``LocalEventBus``  - in-process delivery (local dev, tests, demo).
* ``PubSubEventBus`` - Google Pub/Sub (production). Publishing uses the
  PublisherClient; consumption uses a streaming-pull subscription in a
  background thread. In the Cloud Run deployment the subscription is a
  *push* subscription, so consumption happens through the HTTP push
  endpoint instead (see app/api/routes.py) and ``start_consuming`` is
  not used.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from abc import ABC, abstractmethod
from typing import Any, Callable, Optional

from app.domain.models import PaymentEvent
from app.utils import dumps

logger = logging.getLogger(__name__)


class HandleResult:
    """Outcome of delivering an event to the handler."""

    def __init__(
        self,
        status: str,
        investigation_id: Optional[str] = None,
        incident_id: Optional[str] = None,
        message: str = "",
    ) -> None:
        self.status = status  # processed | duplicate | error | invalid
        self.investigation_id = investigation_id
        self.incident_id = incident_id
        self.message = message

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "investigation_id": self.investigation_id,
            "incident_id": self.incident_id,
            "message": self.message,
        }


class EventBus(ABC):
    @abstractmethod
    def publish(self, event: PaymentEvent) -> None: ...

    @abstractmethod
    def start_consuming(self, handler: Callable[[PaymentEvent], HandleResult]) -> None: ...

    @abstractmethod
    def close(self) -> None: ...


class LocalEventBus(EventBus):
    """Delivers published events to the handler in-process."""

    def __init__(self) -> None:
        self._handler: Optional[Callable[[PaymentEvent], HandleResult]] = None

    def publish(self, event: PaymentEvent) -> None:
        if self._handler is None:
            raise RuntimeError("LocalEventBus has no handler registered")
        # Run in a fresh thread so this is safe from sync or async contexts.
        threading.Thread(
            target=lambda: self._handler(event),  # type: ignore[misc]
            daemon=True,
        ).start()

    def start_consuming(self, handler: Callable[[PaymentEvent], HandleResult]) -> None:
        self._handler = handler

    def close(self) -> None:  # pragma: no cover - trivial
        self._handler = None


class PubSubEventBus(EventBus):
    """Google Pub/Sub based event bus (emulator or cloud)."""

    def __init__(
        self,
        project: str,
        topic: str,
        subscription: str,
        emulator_host: str = "",
        pull: bool = True,
    ) -> None:
        self.project = project
        self.topic_name = topic
        self.subscription_name = subscription
        self.pull = pull
        if emulator_host:
            import os

            os.environ["PUBSUB_EMULATOR_HOST"] = emulator_host
        from google.cloud import pubsub_v1

        self._publisher = pubsub_v1.PublisherClient()
        self._subscriber = pubsub_v1.SubscriberClient()
        self._topic_path = self._publisher.topic_path(project, topic)
        self._subscription_path = self._subscriber.subscription_path(project, subscription)
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def publish(self, event: PaymentEvent) -> None:
        data = dumps(event.model_dump(mode="json")).encode("utf-8")
        self._publisher.publish(
            self._topic_path,
            data,
            event_type=event.event_type,
            transaction_id=event.transaction_id,
        )

    def start_consuming(self, handler: Callable[[PaymentEvent], HandleResult]) -> None:
        if not self.pull:
            logger.info("Pub/Sub consumption is push-based (Cloud Run); skipping pull")
            return

        def _run() -> None:
            def _callback(message: Any) -> None:
                try:
                    payload = json.loads(message.data.decode("utf-8"))
                    result = handler(PaymentEvent.model_validate(payload))
                    if result.status in ("processed", "duplicate"):
                        message.ack()
                    else:
                        message.nack()
                except Exception as exc:  # noqa: BLE001
                    logger.exception("Failed to handle pubsub message: %s", exc)
                    message.nack()

            streaming_pull_future = self._subscriber.subscribe(
                self._subscription_path, callback=_callback
            )
            with self._subscriber:
                try:
                    streaming_pull_future.result(timeout=None)
                except Exception:  # noqa: BLE001
                    streaming_pull_future.cancel()

        self._thread = threading.Thread(target=_run, daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop_event.set()


def build_event_bus(settings: Any) -> EventBus:
    if settings.event_bus == "pubsub":
        return PubSubEventBus(
            project=settings.google_cloud_project,
            topic=settings.topic,
            subscription=settings.subscription,
            emulator_host=settings.pubsub_emulator_host,
        )
    return LocalEventBus()


def run_handle_sync(handler: Callable[..., Any], event: PaymentEvent) -> HandleResult:
    """Synchronous delivery used by the pull consumer / CLI paths."""
    return asyncio.run(handler(event))
