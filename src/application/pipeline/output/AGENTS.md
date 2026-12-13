---
description: "Output: write the report, the CSV and the kept files of a job to the store."
tags: [agents, output]
timestamp: 2026-12-13T12:00:00Z
---

# output

**Bottom line:** the output stage. It writes the outputs of a job and records the run.

## Why

A failed write must give a stable error code and never a half result.

## How

| File | What it holds |
|---|---|
| `stage_export.py` | `ExportStage`: write the outputs and record the run |

- **Errors:** a store error gives `StorageFailed`. A timeout or a cancel gives its own code.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/application/pipeline/output`: runs the tests of this folder.
- **Tests:** `src/application/pipeline/output/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
