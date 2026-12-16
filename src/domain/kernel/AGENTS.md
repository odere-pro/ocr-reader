---
description: "Domain group kernel: rank 0 of the domain features, the report, the error codes, the audit event and the value parsers."
tags: [agents, domain]
timestamp: 2026-12-16T07:34:41Z
---

# kernel

**Bottom line:** this group holds the domain features of rank 0: the report, the error codes, the audit event and the value parsers. A feature here imports only features of this group.

## Why

A fixed rank order keeps the domain free of import cycles. The rules of the domain layer are in [the domain guide](../AGENTS.md).

## How

| Feature | What it does | Imports at load time |
|---|---|---|
| [report/](report/AGENTS.md) | The report model and its schema version | none |
| [errors/](errors/AGENTS.md) | Error codes and the local-model rule | none |
| [audit/](audit/AGENTS.md) | The audit event of a model call | none |
| [values/](values/AGENTS.md) | Money, dates and account ids from text | `report` |

- **Rank:** the import-linter contract "domain groups import down" in `pyproject.toml` holds the rank order.
- **Run:** `uv run pytest src/domain/kernel`: runs the tests of this group.
- **Open items:** [TODO.md](TODO.md).
