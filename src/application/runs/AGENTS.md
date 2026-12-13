---
description: "Runs: run records, cancels, readiness, job limits and the public view of a run."
tags: [agents, runs]
timestamp: 2026-12-13T12:00:00Z
---

# runs

**Bottom line:** the run use cases. They keep run records, stop jobs, report readiness and hide private fields.

## Why

Every interface shows runs the same way and stops a job the same way.

## How

| File | What it holds |
|---|---|
| `runs.py` | Run records |
| `cancel_runs.py` | Cancel a running job |
| `log_reset.py` | Reset the logs |
| `readiness.py` | `ServiceReadiness` |
| `job_scope.py` | `JobScope`: deadline and cancel of one job |
| `public_view.py` | Remove paths and private codes from a run |

- **Deadline:** a waiting model call stops on cancel or deadline through `job_scope.py`.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/application/runs`: runs the tests of this folder.
- **Tests:** `src/application/runs/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
