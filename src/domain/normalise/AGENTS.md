---
description: "Normalise: turn mapped rows into transactions, with honest signs, printed balances and left out rows."
tags: [agents, normalise]
timestamp: 2026-12-13T12:00:00Z
---

# normalise

**Bottom line:** the row normaliser. It turns mapped rows into transactions and marks what it cannot prove.

## Why

A sign or a row that code cannot prove must show as a failing gate, not as a guess.

## How

| File | What it holds |
|---|---|
| `normalise.py` | `Normalised`: rows to transactions |
| `unsigned.py` | Signs when no amount is negative |
| `printed_balances.py` | Opening and closing balance lines |
| `left_out.py` | Rows that the mapping left out |

- **Honest signs (`unsigned.py`):** if no amount is negative, row 1 counts in `unverified_signs`. An opening balance or a written sign can prove it. The `signs_verified` gate then fails, and `straight_through` stays `False`.
- **Printed balances (`printed_balances.py`):** of repeated balance lines, use the one that the oldest or newest row proves. Without a running balance, different lines fail unless all add up. An opening that is maybe carried never proves a sign.
- **Left out rows (`left_out.py`):** an undated amount without a total label fails `rows_left_out`. So does an unmapped table with dated rows. Printed balances can prove the rows. So can a chain that pending rows read by code continue at the newest end.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/domain/normalise`: runs the tests of this folder.
- **Tests:** `src/domain/normalise/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
