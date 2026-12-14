---
name: ocr-debug
description: 'Read ocr-reader scan logs, answer questions about them, follow a parse in progress and debug one run. Use when a parse failed, is stuck or slow, needs review, gives wrong rows, when asked what the logs say, or a server will not start.'
argument-hint: '[diagnose [ID] | logs [FILTERS] | progress | insights [NAME] | run [ID]]'
allowed-tools: Read, Glob, Grep, Bash(uv run ocr-reader inspect *), Bash(uv run ocr-reader validate *), Bash(uv run ocr-reader parse *), Bash(uv run ocr-reader rebuild *), Bash(uv run python .claude/skills/ocr-debug/scripts/debug.py *)
---

# ocr-debug

Find the run. Read its logs. Name the stage. Fix the cause with a test. All reads are offline.

## Run

```bash
uv run python .claude/skills/ocr-debug/scripts/debug.py diagnose [ID]      # newest bad run: cause and what to read
uv run python .claude/skills/ocr-debug/scripts/debug.py insights --all     # short digest of the last 7 days
uv run python .claude/skills/ocr-debug/scripts/debug.py insights top-errors --days 30
uv run python .claude/skills/ocr-debug/scripts/debug.py logs --level error --since 2026-11-01 -n 20   # --before ID pages
uv run python .claude/skills/ocr-debug/scripts/debug.py logs --server api -n 80
uv run python .claude/skills/ocr-debug/scripts/debug.py progress           # running and stalled jobs
uv run python .claude/skills/ocr-debug/scripts/debug.py run [ID]           # metadata, files and events of one job
uv run ocr-reader parse FILE --out out --no-agents --no-learn              # reproduce without model or learning
uv run ocr-reader rebuild out/JOB_ID                                       # after editing debug/page-NNN.md
```

## Sample

```text
$ uv run python .claude/skills/ocr-debug/scripts/debug.py diagnose
run        8ec3719ea7a047f1  job 86b73d22388a4db7  failed  unknown
error      empty_file: The file is empty: send the statement file itself.
stage      read
gates      none
```

## Question to query

| Question | Insight |
|---|---|
| Why do files fail? | `top-errors`, `failed-stage`, `repeat-failures` |
| Why so many reviews? | `north-star-drivers`, `failing-gates`, `unknown-banks` |
| Why slower? | `slow-stages`, `model-speed`, `slow-pages`, `rereads` |
| Is the app healthy? | `errors-by-day`, `error-bursts`, `server-warnings`, `telemetry-failures` |

## Where to look

| Symptom | Read | Then |
|---|---|---|
| `failed_gates` not none | `metadata.json` `quality.gates` | `src/domain/` gate code |
| Wrong model rows | `JOB_ID/debug/page-NNN.md` in `out/` | edit it, then `rebuild` |
| Job `stalled` | `logs --run ID` | check the model server; the process may have ended |
| Server exit 1 or `ended by itself` | `logs --server NAME`, add `--previous` after a restart | fix, then `servers restart NAME` (`ocr-run`) |

## Never

- **Never paste** raw statement text or account numbers into a response or a log.
- **Never hand-edit** `report.json` or `parsed.csv`. Edit the debug input, then run `rebuild`.
- **Never reset** the logs without the user's yes.
