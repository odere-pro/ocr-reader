---
description: "Adapters: the root of the feature folders, and the rules that hold across all features."
tags: [agents, adapters]
timestamp: 2026-12-12T12:00:00Z
---

# adapters

**Bottom line:** each folder here is one feature with its own `AGENTS.md`, `TODO.md` and `tests/`. The rules below hold across features. [src/AGENTS.md](../AGENTS.md) has the feature map.

## Why

Files, models, protocols and storage sit at the edge of the core ([ADR 0002](../../docs/adr/0002-ports-and-adapters.md), [ADR 0004](../../docs/adr/0004-local-only-security.md), [ADR 0006](../../docs/adr/0006-one-service-three-interfaces.md), [ADR 0013](../../docs/adr/0013-feature-folders.md)).

## How

- **No cross-interface imports:** `cli/`, `api/`, `mcp/` and `worker/` never import each other at module level. Only `cli/` may import a sibling, inside a function (`serve-mcp`). They call the inbound ports that `wiring.py` builds.
- **Container entry point:** only `container/run.py` starts `api`, `mcp` and `dashboard`, each inside a function.
- **Shared store:** `cli`, `mcp`, `dashboard` and `container` read runs through `telemetry/`.
- **Folder rules:** the rules of one feature are in the `AGENTS.md` of its folder.
- **Structure check:** `make lint-structure` checks that each feature has `AGENTS.md`, `TODO.md` and `tests/test_*.py`.
