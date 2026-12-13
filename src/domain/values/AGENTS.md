---
description: "Values: parse money, dates and account ids from cell text, with Decimal money."
tags: [agents, values]
timestamp: 2026-12-13T12:00:00Z
---

# values

**Bottom line:** the value parsers. They turn cell text into `Decimal` amounts, dates and account ids, or refuse it.

## Why

A wrong amount or date is a silent error. Code parses each value, and a model never gives a number.

## How

| File | What it holds |
|---|---|
| `values.py` | Amount and date parsers |
| `date_checks.py` | Date order and range checks |
| `ibans.py` | IBAN and account number checks |

- **Decimal money:** use `Decimal` for amounts and balances, never `float`. Money keeps at least two decimals and is never rounded.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/domain/values`: runs the tests of this folder.
- **Tests:** `src/domain/values/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
