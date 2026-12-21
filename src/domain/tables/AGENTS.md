---
description: "Domain group tables: rank 1 of the domain features, the pages, the tables and the column mapping."
tags: [agents, domain]
timestamp: 2026-12-16T07:34:41Z
---

# tables

**Bottom line:** this group holds the domain features of rank 1: the pages, the tables and the column mapping. A feature here imports only features of this group and of `kernel`.

## Why

A fixed rank order keeps the domain free of import cycles. The rules of the domain layer are in [the domain guide](../AGENTS.md).

## How

| Feature | What it does | Imports at load time |
|---|---|---|
| [document/](document/AGENTS.md) | Pages, tables, table checks and reading votes | none |
| [mapping/](mapping/AGENTS.md) | The column mapping and the table layout | `document`, `values` |

- **Rank:** the import-linter contract "domain groups import down" in `pyproject.toml` holds the rank order.
- **Run:** `uv run pytest src/domain/tables`: runs the tests of this group.
- **Open items:** [TODO.md](TODO.md).
