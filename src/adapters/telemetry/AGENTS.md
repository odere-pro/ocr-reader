---
description: "Telemetry: the run database, the event log, metrics, progress and the log sinks, with no document text."
tags: [agents, telemetry]
timestamp: 2026-12-12T12:00:00Z
---

# telemetry

**Bottom line:** the run records. Each run, event and progress step goes to SQLite with IDs, codes, counts and times only.

## Why

The dashboard, the MCP server and the CLI read runs from one store. No record holds document text or PII ([ADR 0004](../../../docs/adr/0004-local-only-security.md)).

## How

| File | What it holds |
|---|---|
| `schema.py` | The SQLite schema, `connect` and `migrate` |
| `sqlite.py, async_store.py` | `SqliteRunStore` and its queue |
| `event_log.py, run_log.py, queries.py` | Read pages of events and runs |
| `progress.py, cancels.py` | Live progress and cancel requests |
| `logs.py, sinks.py, private.py` | Log handlers and the redaction of fields |
| `insights.py` | Run statistics for the dashboard |

- **SQLite:** open with `PRAGMA journal_mode = WAL` and `busy_timeout = 5000` (`schema.py`).
- **No content:** a log line or an event holds no document text. `sinks.py` redacts the fields.
- **Tracing:** `traced` (`private.py`) builds the run recorder with `include_content=False` on the host and in the container. The run database gets no document text. This is regcheck GDPR-04.
- **File names:** the host run database keeps the file name on purpose, for the run list and the cancel list. A file name can hold personal data. With `content_free_log = true` the recorder drops it.
- **Run:** `uv run pytest src/adapters/telemetry`: runs the tests of this folder.
- **Tests:** `src/adapters/telemetry/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
