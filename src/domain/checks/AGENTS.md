---
description: "Domain group checks: rank 3 of the domain features, the quality gates and the safe export."
tags: [agents, domain]
timestamp: 2026-12-16T07:34:41Z
---

# checks

**Bottom line:** this group holds the domain features of rank 3: the quality gates and the safe export. A feature here imports only features of this group and of the lower groups.

## Why

A fixed rank order keeps the domain free of import cycles. The rules of the domain layer are in [the domain guide](../AGENTS.md).

## How

| Feature | What it does | Imports at load time |
|---|---|---|
| [gates/](gates/AGENTS.md) | Quality gates and the balance chain proof | `banks`, `document`, `mapping`, `normalise`, `recipe`, `report` |
| [export/](export/AGENTS.md) | The safe CSV and the compare to a truth file | `report`, `values` |

- **Rank:** the import-linter contract "domain groups import down" in `pyproject.toml` holds the rank order.
- **Run:** `uv run pytest src/domain/checks`: runs the tests of this group.
- **Open items:** [TODO.md](TODO.md).
