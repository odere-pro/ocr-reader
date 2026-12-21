---
description: "Skill ocr-debug: read the scan logs, follow a parse in progress and debug one run."
tags: [readme, skills]
timestamp: 2026-12-06T22:22:05Z
---

# ocr-debug

Read the scan logs, ask them fixed questions, follow a parse in progress and debug one run.

## Get started

```bash
uv run python .claude/skills/ocr-debug/scripts/debug.py diagnose
```

- **Problem:** the evidence of a failed parse is in `metadata.json`, `events.jsonl`, `debug/` and the server logs.
- **Arguments:** `[--out DIR] [--db FILE]`, then `run`, `diagnose`, `logs`, `progress` or `insights`. Each has `--help`.
- **Data:** the run database, `<out>/ocr-reader.db` by default. `--db PATH` reads another run database, for example the database of a container. If there is no database, `logs` reads `events.jsonl`.
- **Queries:** `src/adapters/telemetry/insights.py`. The dashboard SQL page lists the same queries.
- **Claude loads it:** when a parse failed, is stuck, needs review or gives wrong rows. A question about the logs also loads it.
- **Test:** `make test skills SKILL=ocr-debug`.

## Folder

```text
ocr-debug/
  SKILL.md                # what Claude runs
  scripts/debug.py        # runs, logs, progress and insights
  scripts/debug_test.py   # its test
```
