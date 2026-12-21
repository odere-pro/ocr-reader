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
| `date_checks.py` | Date order and range checks |
| `unsigned.py` | Signs when no amount is negative |
| `printed_balances.py` | Opening and closing balance lines |
| `left_out.py` | Rows that the mapping left out |

- **Honest signs (`unsigned.py`):** if no amount is negative, code adds 1 to `unverified_signs` for the oldest row. An opening balance or a written sign can prove the sign of that row. If `unverified_signs` is above 0, the `signs_verified` gate fails and `straight_through` stays `False`.
- **Printed balances (`printed_balances.py`):** if a balance line repeats, use the line that the oldest or newest row proves. Without a running balance, different lines fail unless all add up. An opening balance that equals a row balance never proves a sign. The exception is an opening that the file prints at the oldest end of the table. Any other such opening can be a balance that the file carried over from that row.
- **Left out rows (`left_out.py`):** an undated amount without a total label fails `rows_left_out`. So does an unmapped table with dated rows. If the printed opening plus the sum of the rows equals the printed closing, the gate does not run. Pending rows also pass when the balance chain holds and they continue it at the newest end. Code, not the model, must read their pages. The balance of each pending row must equal the balance before it plus its amount.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/domain/statement/normalise`: runs the tests of this folder.
- **Tests:** `src/domain/statement/normalise/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
