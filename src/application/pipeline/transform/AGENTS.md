---
description: "Transform: map and normalise the table, run each account, learn a clean recipe and build the report."
tags: [agents, transform]
timestamp: 2026-12-13T12:00:00Z
---

# transform

**Bottom line:** the transform stage. It turns the read tables into a checked report and learns a recipe when the run is clean.

## Why

Only a clean run can teach a recipe ([ADR 0003](../../../../docs/adr/0003-deterministic-first.md)).

## How

| File | What it holds |
|---|---|
| `stage_transform.py` | The transform stage |
| `attempt.py` | One attempt of a recipe |
| `account_runs.py` | Run the recipe per account |
| `reread_record.py` | Record a repair re-read |
| `report_build.py` | Build the `StatementReport` |

- **Learn only clean recipes:** save a recipe only when every gate passed and the method is `alias` or `model`. The bank needs a name and `bank.confidence >= ACCEPT`. Never learn from a bank file.
- **More learn rules:** require 3 or more rows and empty `parse_errors`. A model mapping also needs a balance check. Both learn flags must be on.
- **No draft for a known header:** if every column name is a known alias and a field is still missing, fail with `no_table_found`. Do not call the model. No column is left for it to map.
- **Several accounts (`account_runs.py`):** run the recipe once per account. Never learn a recipe from such a file.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/application/pipeline/transform`: runs the tests of this folder.
- **Tests:** `src/application/pipeline/transform/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
