---
description: "No model: the page reader of a process that has no model server."
tags: [agents, no_model]
timestamp: 2026-12-14T20:15:04Z
---

# no_model

**Bottom line:** `NoModelOCR` reads no page. Each call raises `ModelUnavailable`, so a scan or a photo fails with `model_unavailable` and the process does not crash.

## Why

The worker and a process with `provider = "none"` have no model server. They still need a page reader for the service. The `models/` package loads `httpx` at import, and the worker must not load it ([ADR 0010](../../../docs/adr/0010-out-of-process-reader.md)).

## How

| File | What it holds |
|---|---|
| `no_model.py` | `NoModelOCR`: raises `ModelUnavailable` for each page |

- **Wiring:** `wiring.py` uses `NoModelOCR` when the configuration gives no page reader.
- **Imports:** this folder imports only `application.ports` and `domain.kernel.errors`. Never import `models/` or `httpx` here.
- **Run:** `uv run pytest src/adapters/no_model`: runs the tests of this folder.
- **Tests:** `src/adapters/no_model/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
