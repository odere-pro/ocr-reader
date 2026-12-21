---
description: "Open items of gateway."
tags: [todo, gateway]
timestamp: 2026-12-16T12:00:00Z
---

# TODO: gateway

**Bottom line:** 3 open items. Remove an item when it is done.

| Item | Why it is open | Who decides |
|---|---|---|
| Move the in-process model calls of `wiring.py` to `Gateway` | The containers send each model call through the sidecar and `Gateway`. A host process with no sidecar socket keeps `_ModelGate` | developer |
| Refuse a prompt with personal data before a remote route | The PII check is in `application.model_calls.untrusted`, and `gateway` imports no app package. The host must give a check function | owner |
| Check the program that serves the model port | The check of `src/security.py` runs `lsof`. It needs a port in `gateway` before it can move | owner |
