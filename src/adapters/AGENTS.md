---
description: "Adapters: the root of the feature folders, and the rules that hold across all features."
tags: [agents, adapters]
timestamp: 2026-12-12T12:00:00Z
---

# adapters

**Bottom line:** each folder here is one feature with its own `AGENTS.md`, `TODO.md` and `tests/`. The rules below hold across features.

## Why

Files, models, protocols and storage sit outside the core ([ADR 0002](../../docs/adr/0002-ports-and-adapters.md), [ADR 0004](../../docs/adr/0004-local-only-security.md), [ADR 0006](../../docs/adr/0006-one-service-three-interfaces.md), [ADR 0013](../../docs/adr/0013-feature-folders.md)).

## How

| Feature | What it does | Imports at load time |
|---|---|---|
| `readers/` | Read each file format into a table or page images | core |
| `models/` | The one local model client, its prompts and its gate | core |
| `no_model/` | The page reader of a process with no model server | core |
| `banks/` | The bank registry in TOML | `domain` |
| `recipes/` | The recipe store and the built-in recipes | `domain` |
| `store/` | Job folders and artifact files | core |
| `telemetry/` | The run database, events, metrics and logs | core, `banks` |
| `dashboard/` | The local dashboard over the run database: the JSON, the actions and the built pages of `dashboard-ui/` | `telemetry` |
| `cli/` | The `ocr-reader` command and its exit codes | core; other features inside a function only |
| `api/` | The local HTTP API with Swagger | core |
| `mcp/` | The MCP server: tools and resources | core, `banks`, `recipes`, `telemetry` |
| `worker/` | The stdio worker for a host app | core |
| `container/` | The container start of the api, mcp and dashboard | `api`, `dashboard`, `mcp`, `telemetry` inside a function only |
| `sidecar/` | The model door, the events and the run records on a Unix socket | core, `ops`; `models` and `telemetry` inside a function only |
| `sidecar_client/` | The outbound ports of the core over the sidecar socket | core, `ops`, `sidecar.wire` |

- **No cross-interface imports:** `cli/`, `api/`, `mcp/` and `worker/` never import each other at module level. Only `cli/` can import a sibling, inside a function (`serve-mcp`). They call the inbound ports that `wiring.py` builds.
- **Container entry point:** only `container/run.py` starts `api`, `mcp` and `dashboard`, each inside a function.
- **Shared store:** `cli`, `mcp`, `dashboard` and `container` read runs through `telemetry/`.
- **Folder rules:** the rules of one feature are in the `AGENTS.md` of its folder.
- **Folder check:** `make lint structure` checks that each feature has `AGENTS.md`, `TODO.md` and `tests/test_*.py`.
