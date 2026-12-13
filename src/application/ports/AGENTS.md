---
description: "Ports: the Protocols between the core and the adapters, and the engine settings."
tags: [agents, ports]
timestamp: 2026-12-13T12:00:00Z
---

# ports

**Bottom line:** the ports. The core calls readers, models and stores only through these Protocols.

## Why

The core stays free of adapters, and tests use fakes ([ADR 0002](../../../docs/adr/0002-ports-and-adapters.md)).

## How

| File | What it holds |
|---|---|
| `ports.py` | The inbound and outbound Protocols |
| `settings.py` | `EngineSettings` |

- **Bytes and text, not paths:** use cases never read paths from untrusted options. Pass `expected_csv_text: str`, never a `Path`.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/application/ports`: runs the tests of this folder.
- **Tests:** `src/application/ports/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
