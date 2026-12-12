---
description: "Map of the source folders: three layers, one folder per adapter feature, the call order of one parse and the import rules."
tags: [agents, src]
timestamp: 2026-12-12T12:00:00Z
---

# src

**Bottom line:** `src/` holds three layers. `domain/` and `application/` are the core. Each folder in `adapters/` is one feature with its own docs and tests. Only `wiring.py` builds the service.

## Why

The layers keep the rules testable without I/O ([ADR 0002](../docs/adr/0002-ports-and-adapters.md)). A folder for each feature keeps its facts, open items and tests next to its code ([ADR 0013](../docs/adr/0013-feature-folders.md)).

## How

| Folder | Kind | What it does | Imports at load time |
|---|---|---|---|
| `domain/` | core | Pure rules and models: report, recipes, gates, banks, values | none |
| `application/` | core | Use cases, the pipeline stages and the ports | `domain` |
| `adapters/readers/` | feature | Read each file format into a table or page images | core |
| `adapters/models/` | feature | The one local model client, its prompts and its gate | core |
| `adapters/banks/` | feature | The bank registry in TOML | `domain` |
| `adapters/recipes/` | feature | The recipe store and the built-in recipes | `domain` |
| `adapters/store/` | feature | Job folders and artifact files | core |
| `adapters/telemetry/` | feature | The run database, events, metrics and logs | core, `banks` |
| `adapters/dashboard/` | feature | The local dashboard over the run database | `telemetry` |
| `adapters/cli/` | entry point | The `ocr-reader` command and its exit codes | core; other features inside a function only |
| `adapters/api/` | entry point | The local HTTP API with Swagger | core |
| `adapters/mcp/` | entry point | The MCP server: tools and resources | core, `banks`, `recipes`, `telemetry` |
| `adapters/worker/` | entry point | The stdio worker for a host app | core |
| `adapters/container/` | entry point | The container start of the api, mcp and dashboard | `api`, `dashboard`, `mcp`, `telemetry` inside a function only |

- **Call order of one parse:** a reader makes a table or page images. The pipeline in `application/` finds the bank and the recipe. It calls the model through `models/` only when no recipe fits. The domain gates check the result, and `store/` and `telemetry/` keep it.
- **Import rules:** the core never imports `adapters` or `wiring`. The entry points `cli`, `api`, `mcp` and `worker` never import each other at load time. `tests/test_architecture.py` holds these rules.
- **Run:** `make test`: runs the tests of all folders.
- **Open items:** [TODO.md](TODO.md) holds the kit gaps and the owner questions. Each feature has its own `TODO.md`.
- **Tests:** a test of one feature sits in `adapters/<feature>/tests/`. Tests of the core, of several features and end to end sit in `tests/`.

### Add a feature

1. Make the folder `src/adapters/<feature>/` with `__init__.py`.
2. Add `tests/test_*.py` with a `pytest.mark.req` mark.
3. Add `AGENTS.md` with front matter, `# <feature>`, a Bottom line, `## Why` and `## How`.
4. Add `TODO.md` with front matter, `# TODO: <feature>`, the Bottom line and the item table.
5. Add a row to the map in this file.
