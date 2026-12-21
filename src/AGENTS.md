---
description: "Map of the source folders: three layers, one folder per adapter feature, the call order of one parse and the import rules."
tags: [agents, src]
timestamp: 2026-12-12T12:00:00Z
---

# src

**Bottom line:** `src/` holds three layers: `domain/`, `application/` and `adapters/`. The root `ops/` holds standalone operations modules. Each folder in a layer is one feature with its own docs and tests. Only `wiring.py` builds the service.

## Why

The layers keep the rules testable without I/O ([ADR 0002](../docs/adr/0002-ports-and-adapters.md)). A folder for each feature keeps its facts, open items and tests next to its code ([ADR 0013](../docs/adr/0013-feature-folders.md)).

## How

| Layer | Features | Imports at load time |
|---|---|---|
| [domain/](domain/AGENTS.md) | `kernel/` (`report`, `errors`, `audit`, `values`), `tables/` (`document`, `mapping`), `statement/` (`normalise`, `recipe`, `banks`), `checks/` (`gates`, `export`) | domain features of the same or a lower group only |
| [application/](application/AGENTS.md) | `ports`, `validate`, `model_calls`, `runs`, `pipeline` (with `extract`, `transform`, `output`) | core features only |
| [adapters/](adapters/AGENTS.md) | `readers`, `models`, `no_model`, `banks`, `recipes`, `store`, `telemetry`, `dashboard`, `cli`, `api`, `mcp`, `worker`, `container`, `sidecar`, `sidecar_client` | core, and the features that each guide names |
| [ops/](ops/AGENTS.md) | `frames`, `secure`, `gateway`, `observe` | the standard library and its own third-party library only |

- **Call order of one parse:** a reader makes a table or page images. The pipeline in `application/` finds the bank and the recipe. It calls the model through `models/` only when no recipe fits. The domain gates check the result, and `store/` and `telemetry/` keep it.
- **Import rules:** a domain feature imports only domain features of its own group or a lower group. An application feature imports only core features. The core never imports `adapters` or `wiring`, and the core features have no import cycle. The entry points `cli`, `api`, `mcp`, `sidecar` and `worker` never import each other at load time. `tests/test_architecture.py` and `make lint layers` hold these rules.
- **Run:** `make test all`: runs the tests of all folders.
- **Open items:** [TODO.md](TODO.md) holds the kit gaps and the owner questions. Each feature has its own `TODO.md`.
- **Tests:** a test of one feature sits in `<layer>/<feature>/tests/`, and a pipeline stage test in `application/pipeline/<stage>/tests/`. Tests of several features and end to end sit in `tests/`.

### Add a feature

1. Make the folder `src/<layer>/<feature>/` with `__init__.py`. A domain feature goes in its group: `src/domain/<group>/<feature>/`.
2. Add `tests/test_*.py` with a `pytest.mark.req` mark. If the feature has over 1,000 lines, split it into sub-features and add its folder to `roots` in `devkit.toml`.
3. Add `AGENTS.md` with front matter, `# <feature>`, a Bottom line, `## Why` and `## How`.
4. Add `TODO.md` with front matter, `# TODO: <feature>`, the Bottom line and the item table.
5. Add a row to the table in the guide of its layer, and a link in `llms.txt`.
