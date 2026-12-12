---
description: "Store: job folders and artifact files, written whole or not at all."
tags: [agents, store]
timestamp: 2026-12-12T12:00:00Z
---

# store

**Bottom line:** the artifact store. It writes the report, the CSV and the metadata of each job into a job folder.

## Why

A crash must not leave a half file that a reader takes as a result.

## How

| File | What it holds |
|---|---|
| `fs.py` | `FsArtifactStore` and `safe_name` |
| `capped.py` | `CappedArtifactStore`: keeps at most `MAX_JOBS` jobs |
| `memory.py, discard.py` | Stores that keep jobs in memory or keep no files |
| `job_lock.py` | `job_lock`: one writer per job |

- **Atomic writes:** write to a temp file, then `os.replace` (`fs.py`).
- **Names:** build a file name only with `safe_name`.
- **Run:** `uv run pytest src/adapters/store`: runs the tests of this folder.
- **Tests:** `src/adapters/store/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
