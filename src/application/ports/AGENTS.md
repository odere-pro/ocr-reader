---
description: "Ports: the Protocols between the core and the adapters, their fakes, and the engine settings."
tags: [agents, ports]
timestamp: 2026-12-13T12:00:00Z
---

# ports

**Bottom line:** the ports. The core calls readers, models and stores only through these Protocols. The interfaces call the core only through the inbound Protocols.

## Why

The core stays free of adapters, and tests use fakes ([ADR 0002](../../../docs/adr/0002-ports-and-adapters.md)).

## How

| File | What it holds |
|---|---|
| `inbound.py` | The Protocols that the interfaces call: parse, inspect, validate, runs, cancels, log reset and the interface views |
| `outbound.py` | The Protocols that the core calls: readers, models, stores, recipes, banks and the run log |
| `settings.py` | `EngineSettings` |
| `clock.py` | `Clock`: `now()` and `monotonic()` |
| `fakes.py` | One fake for each port, `FAKES` (port name to fake) and `FixedClock` |

- **Narrow ports:** a Protocol has 2 methods or fewer. Split a wide port by role, for example `ArtifactReader`, `ArtifactWriter` and `RunArchive`. A Protocol that only joins narrow ports (`ArtifactStore`, `RecipeStore`, `DocumentSource`, `RunCancelStore`) is for a caller that needs all of them.
- **Fakes and contracts:** each port has a fake in `FAKES`. Each port has a `test_contract_*.py` that names it in `CONTRACTS`. That test runs the same checks on the fake and on the real adapter. `src/application/ports/tests/test_port_rules.py` holds these rules.
- **Clock:** the core gets time only from `Clock`. `Clock.now()` gives an aware UTC `datetime`, never a local or naive time. `wiring.py` gives `SystemClock`. Tests give `FixedClock`. `tests/test_boundary_reads.py` holds this rule and the environment rule.
- **Bytes and text, not paths:** use cases never read paths from untrusted options. Pass `expected_csv_text: str`, never a `Path`.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/application/ports`: runs the tests of this folder.
- **Tests:** `src/application/ports/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
