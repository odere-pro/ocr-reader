---
description: "Pipeline: the parse service and its option checks, with the stages in three sub-features."
tags: [agents, pipeline]
timestamp: 2026-12-13T12:00:00Z
---

# pipeline

**Bottom line:** the parse service. `ParseStatementService` runs extract, transform and output for one file.

## Why

The pipeline is over 1,000 lines, so its stages are sub-features with their own docs and tests.

## How

| File | What it holds |
|---|---|
| `pipeline.py` | `ParseStatementService` |
| `parse_options.py` | Check the parse options |
| `surface_views.py` | `SurfaceViews`: the inbound view ports (`PublicRunView`, `ValidateAccounts`, `SurfaceInput`, `RunDeadline`) that `wiring.py` gives to the interfaces |
| `extract/` | Read pages and re-read them |
| `transform/` | Map, normalise, learn and build the report |
| `output/` | Write the outputs |

- **Split pipeline:** keep `pipeline.py` and the three stages separate. Do not grow one orchestrator.
- **Imports:** a stage imports a sibling stage by its inner module path, never `application.pipeline`.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/application/pipeline`: runs the tests of this folder.
- **Tests:** the tests of the sub-features. Tests of the whole pipeline sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
