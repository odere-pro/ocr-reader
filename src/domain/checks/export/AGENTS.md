---
description: "Export: the formula-safe CSV and the compare of a CSV to a truth file."
tags: [agents, export]
timestamp: 2026-12-13T12:00:00Z
---

# export

**Bottom line:** the CSV export. No cell of its CSV can start a formula. It also compares a CSV to a truth file.

## Why

A spreadsheet runs a cell that starts with `=`. The export makes each cell safe ([ADR 0004](../../../../docs/adr/0004-local-only-security.md)).

## How

| File | What it holds |
|---|---|
| `export.py` | The CSV dialects and the cell guard |
| `compare.py` | `compare_text` and `compare_grids` |

- **CSV safety:** `export.py` neutralises a leading `=`, `+`, `-`, `@`, tab, carriage return or newline in every string cell. Whitespace, invisible and fullwidth characters do not hide it.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/domain/checks/export`: runs the tests of this folder.
- **Tests:** `src/domain/checks/export/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
