---
name: ocr-meta
description: 'Query ocr-reader development metadata (run stats, errors, banks, model timings, system limits, cassettes vs golden) read-only. Use for "how did runs go", "which limits", "which errors", "model timings", "cassettes".'
argument-hint: '[runs | errors | banks | models | limits TOPIC | cassettes | sql QUERY]'
allowed-tools: Read, Glob, Grep, Bash(uv run python .claude/skills/ocr-meta/scripts/meta.py *)
---

# ocr-meta

Read the run store, `docs/limits.md` and the golden files. Never edit them.

## Run

```bash
uv run python .claude/skills/ocr-meta/scripts/meta.py runs -n 10        # KPI summary + last N runs
uv run python .claude/skills/ocr-meta/scripts/meta.py errors            # failures by error_code
uv run python .claude/skills/ocr-meta/scripts/meta.py banks             # runs per bank
uv run python .claude/skills/ocr-meta/scripts/meta.py models            # model call timings
uv run python .claude/skills/ocr-meta/scripts/meta.py limits loopback     # docs/limits.md rows for a topic
uv run python .claude/skills/ocr-meta/scripts/meta.py cassettes         # cassette and golden per corpus file
uv run python .claude/skills/ocr-meta/scripts/meta.py sql "SELECT status, COUNT(*) FROM runs GROUP BY status"
uv run python .claude/skills/ocr-meta/scripts/meta.py --db out/other.db runs   # --db goes before the subcommand
```

## Sample

```text
$ uv run python .claude/skills/ocr-meta/scripts/meta.py runs -n 2
## Summary            (one wide KPI row, trimmed here)
## Last 2 runs
| created | filename | status | error_code | rows | accuracy | total_s |
|---|---|---|---|---|---|---|
| 2026-11-28T20:27:25.849717Z | swift.sta | ok |  | 4 |  | 0.011 |
| 2026-11-28T20:27:22.201613Z | swift.sta | ok |  | 4 |  | 0.011 |
$ uv run python .claude/skills/ocr-meta/scripts/meta.py cassettes
| file | cassette | golden | golden status |
|---|---|---|---|
| digital.pdf | missing | present | ok |
```

## Data

| Item | Value |
|---|---|
| **Database** | `ocr-reader.db` in `out/`, opened read-only; a missing file prints a message and exits 1 |
| **Tables** | `runs`, `pages`, `events`, `services` |
| **Views** | `v_kpi`, `v_daily`, `v_input_mix`, `v_interfaces`, `v_recipe_methods`, `v_recipes`, `v_banks`, `v_errors`, `v_models`, `v_model_calls` |
| **SQL limits** | `SELECT`, `WITH`, `VALUES`, `EXPLAIN` only; 500 rows; 3 s |
| **Cassette `missing`** | No recorded model replay; record with `make golden-refresh` |

## Steps

1. **Pick:** use the subcommand that answers the question. Use `sql` only when no subcommand does.
2. **Answer:** quote the table rows. Name the subcommand that you ran.
3. **New measurement:** add a row and its test to `docs/limits.md`. Never add a history note.

## Never

- **Never write** to `out/` or the database.
- **Never run** `make golden-refresh` without the user's yes. It calls the real model.
