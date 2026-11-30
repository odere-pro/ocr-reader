# ocr-debug

Read the scan logs, ask them ready-made questions, follow a parse in progress and debug one run.

## Get started

```bash
uv run python .claude/skills/ocr-debug/scripts/debug.py diagnose
```

- **Problem:** a failed parse spreads its evidence over `metadata.json`, `events.jsonl`, `debug/` and server logs.
- **Arguments:** `[--out DIR] [--db FILE]`, then `run`, `diagnose`, `logs`, `progress` or `insights`. Each has `--help`.
- **Data:** the run database, also of a container. `logs` reads `events.jsonl` when there is no database.
- **Queries:** `src/adapters/telemetry/insights.py`. The dashboard SQL page lists the same ones.
- **Claude loads it:** when a parse failed, is stuck, needs review or gives wrong rows, or when asked about the logs.
- **Test:** `make test-skills SKILL=ocr-debug`.

## Folder

```text
ocr-debug/
  SKILL.md                # what Claude runs
  scripts/debug.py        # runs, logs, progress and insights
  scripts/debug_test.py   # its test
```
