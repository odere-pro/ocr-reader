---
description: "Mapping: map the columns of a table to report fields, and find the layout of a table."
tags: [agents, mapping]
timestamp: 2026-12-13T12:00:00Z
---

# mapping

**Bottom line:** the column mapping. It decides which column holds the date, the amount and the balance.

## Why

A recipe saves a mapping, so the next file of a layout needs no model ([ADR 0003](../../../../docs/adr/0003-deterministic-first.md)).

## How

| File | What it holds |
|---|---|
| `mapping.py` | The column mapping and its aliases |
| `layout.py` | Find the header and the layout of a table |

- **Code first:** an alias match comes before a model mapping.
- **Gaps (`alias_gaps`):** if every column matches an alias, `alias_gaps` returns the missing fields. If one column has no alias, it returns an empty list.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/domain/tables/mapping`: runs the tests of this folder.
- **Tests:** `src/domain/tables/mapping/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
