---
description: "Report: the StatementReport model, its schema version and the run info that each report carries."
tags: [agents, report]
timestamp: 2026-12-13T12:00:00Z
---

# report

**Bottom line:** the output contract. `StatementReport` is the one result of a parse, and `SCHEMA_VERSION` names its shape.

## Why

Every interface returns the same report. A change to its shape breaks callers, so it needs a new version ([ADR 0005](../../../../docs/adr/0005-output-contract-and-errors.md)).

## How

| File | What it holds |
|---|---|
| `report.py` | `StatementReport`, `Transaction`, `AccountStatement`, `SCHEMA_VERSION` |
| `run_info.py` | The run facts in a report |

- **Fixed schema:** `report.py` holds `SCHEMA_VERSION = "3.1"`. Change a field only with a new version and new files in `tests/snapshots/`.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/domain/kernel/report`: runs the tests of this folder.
- **Tests:** `src/domain/kernel/report/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
