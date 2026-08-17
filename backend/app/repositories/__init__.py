# Copyright 2026 TRACE contributors
# Licensed under the Apache License, Version 2.0.

"""Repository layer: persistence behind interfaces.

Two implementations exist:
  * ``InMemoryStore``  - hermetic tests / local dev (no GCP needed)
  * ``FirestoreStore`` - production state on Google Cloud

Tools, services and the agent only ever depend on the interfaces in
``base.py``, so real integrations can replace the in-memory simulator
without touching agent code.
"""
