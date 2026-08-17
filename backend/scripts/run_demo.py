#!/usr/bin/env python3
"""Terminal demo: fire payment.settlement_failed for TX-847291 and watch
TRACE investigate, remediate and resolve autonomously.

Usage:
    python scripts/run_demo.py                # scripted model (offline)
    GOOGLE_API_KEY=... python scripts/run_demo.py   # Gemini

Requires the backend deps (pip install -r requirements.txt).
"""

from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.config import Settings  # noqa: E402
from app.container import Container  # noqa: E402
from app.domain.models import PaymentEvent  # noqa: E402


async def main() -> None:
    settings = Settings(model_mode="auto", storage="memory", event_bus="local")
    container = Container(settings)
    container.seed_if_empty()

    print("=" * 64)
    print("TRACE — autonomous payment operations investigator")
    print(f"model mode : {settings.effective_model_mode}")
    print(f"transaction: TX-847291  (settlement FAILED: PROVIDER_TIMEOUT)")
    print("=" * 64)

    event = PaymentEvent(
        event_id="evt-demo-001",
        event_type="payment.settlement_failed",
        transaction_id="TX-847291",
        source="payment-simulator",
    )
    print("\n[event] payment.settlement_failed -> TX-847291\n")
    result = await container.event_handler.handle(event)
    assert result.status == "processed", result.message

    inv = container.store.get_investigation(result.investigation_id)
    print("[investigation] " + inv.investigation_id)
    for t in inv.timeline:
        print(f"   {t.code:<28} {t.message}")
    print()
    print(f"root cause      : {inv.root_cause} (confidence {inv.confidence})")
    print(f"policy decision : {inv.policy_decision}")
    print(f"executed action : {inv.executed_action and inv.executed_action['action_type']}")
    print(f"verification    : {inv.verification.get('message')}")
    print(f"final status    : {inv.final_status}")
    settlement = container.simulator.get_settlement("TX-847291")
    print(f"settlement      : {settlement.status} (retries={settlement.retry_count})")
    print(f"ledger          : {container.simulator.get_ledger_entry('TX-847291').status}")


if __name__ == "__main__":
    asyncio.run(main())
