---
description: "Observe: events with codes, IDs, counts and times only, a JSON lines sink and metrics from events."
tags: [agents, observe]
timestamp: 2026-12-16T12:00:00Z
---

# observe

**Bottom line:** an event has a name, a time and fields from an allow-list. A field value is a token, a number, a flag or null. A text value or a field off the list gives `internal`.

## Why

Logs, events and metrics hold IDs, counts and times, never document text (rule 2).

## How

| File | What it holds |
|---|---|
| `events.py` | `make_event`, `Recorder` and `SystemClock` |
| `sinks.py` | `JsonlSink` and `parse_line` |
| `metrics.py` | `Metrics` and `metrics`: counts by event and code, times and totals |
| `config.py` | `ObserveConfig`: the field allow-list |
| `codes.py` | The code strings of `observe` |
| `errors.py` | `ObserveError` with its code in `code` |
| `ports.py` | `Event`, `EventSink` and `Clock` |
| `fakes.py` | `MemorySink` and `FakeClock` |

- **Tokens:** a string value matches `TOKEN` in `events.py`: no space, at most 128 characters.
- **Text fields:** the allow-list cannot hold a name of `TEXT_NAMES` in `config.py`. A text value is a code bug, so it gives `internal`.
- **Sink:** `JsonlSink` writes to a stream that the caller opens. `parse_line` reads a line back with the same checks.
- **Contract:** `src/ops/observe/tests/test_sink_contract.py` runs the same checks on `MemorySink` and on `JsonlSink`.
- **Run:** `uv run pytest src/ops/observe`.
- **Open items:** [TODO.md](TODO.md).

### Reuse in another project

1. Put the folder `src/ops/observe/` in `ops/observe/` in the other project. It needs no third-party library.
2. Make the configuration: `ObserveConfig.from_mapping({"fields": ["run_id", "code", "ms"]})`.
3. Map the codes of `codes.py` to the codes of the other project.
