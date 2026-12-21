---
description: "Application layer: the feature root of the use cases, the ports and the parse pipeline."
tags: [agents, application]
timestamp: 2026-12-12T12:00:00Z
---

# application

**Bottom line:** each folder here is one use-case feature. It has its own `AGENTS.md`, `TODO.md` and tests. `pipeline/` has over 1,000 lines, so it is a feature root too.

## Why

The use cases stay the same for each interface and each adapter ([ADR 0002](../../docs/adr/0002-ports-and-adapters.md), [ADR 0006](../../docs/adr/0006-one-service-three-interfaces.md), [ADR 0013](../../docs/adr/0013-feature-folders.md)).

## How

| Feature | What it does | Imports at load time |
|---|---|---|
| [ports/](ports/AGENTS.md) | The Protocols and the engine settings | domain |
| [validate/](validate/AGENTS.md) | Validate, inspect and guard a recipe | `ports`, domain |
| [model_calls/](model_calls/AGENTS.md) | The two model tasks, untrusted text, provenance | `ports`, domain |
| [runs/](runs/AGENTS.md) | Runs, cancels, readiness, job limits, public view | `ports`, domain |
| [pipeline/](pipeline/AGENTS.md) | The parse service; stages in `extract/`, `transform/`, `output/` | all application features, domain |

- **No adapter imports:** depend only on domain features and the Protocols in `ports/`.
- **Imports:** import another feature by its package name. Inside a feature, and between the pipeline stages, import the inner module.
- **Re-exports:** a feature `__init__.py` lists in `__all__` the names that other features import.
- **Checks:** `tests/test_architecture.py` holds the import rules and the rule that core features have no import cycle. `make lint-layers` holds the import contracts in `pyproject.toml`.
