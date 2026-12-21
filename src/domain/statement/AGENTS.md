---
description: "Domain group statement: rank 2 of the domain features, the transactions, the recipe and the bank rules."
tags: [agents, domain]
timestamp: 2026-12-16T07:34:41Z
---

# statement

**Bottom line:** this group holds the domain features of rank 2: the transactions, the recipe and the bank rules. A feature here imports only features of this group, of `tables` and of `kernel`.

## Why

A fixed rank order keeps the domain free of import cycles. The rules of the domain layer are in [the domain guide](../AGENTS.md).

## How

| Feature | What it does | Imports at load time |
|---|---|---|
| [normalise/](normalise/AGENTS.md) | Rows to transactions: signs, balances, dates, left out rows | `document`, `mapping`, `report`, `values` |
| [recipe/](recipe/AGENTS.md) | The recipe model and its safe patterns | `document`, `mapping`, `normalise`, `report`, `values` |
| [banks/](banks/AGENTS.md) | Bank rules, statement codes, the account IBAN and the account split | `document`, `mapping`, `report`, `values` |

- **Rank:** the import-linter contract "domain groups import down" in `pyproject.toml` holds the rank order.
- **Run:** `uv run pytest src/domain/statement`: runs the tests of this group.
- **Open items:** [TODO.md](TODO.md).
