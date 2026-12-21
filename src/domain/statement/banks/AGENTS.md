---
description: "Banks: bank rules, statement codes and the split of one file into accounts."
tags: [agents, banks]
timestamp: 2026-12-13T12:00:00Z
---

# banks

**Bottom line:** the bank rules. They name the bank from codes in the file and split a file with several accounts.

## Why

Code finds the bank before the pipeline asks a model ([ADR 0003](../../../../docs/adr/0003-deterministic-first.md)).

## How

| File | What it holds |
|---|---|
| `banks.py` | `BankRule`, `header_text()` and `ACCEPT` |
| `account_iban.py` | The IBAN of the account from the header |
| `statement_codes.py` | The bank of a bank file |
| `account_split.py` | Split a file into accounts |
| `statement_gates.py` | Gates of the statements in one file |

- **Header isolation:** `header_text()` drops table rows and transaction lines. After the last row only codes and labelled facts count. Several IBANs or account numbers without a deciding label give none.
- **Bank files (`statement_codes.py`):** only the account's own IBAN, the servicer BIC and the exact OFX sign-on name give the bank. They give it only when every statement agrees.
- **Accounts (`account_split.py`):** split a file only when every page with rows names its account and one currency. Any doubt keeps one report and the failing `multi_account` gate. A gate detail names an account by its place, never by its number.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/domain/statement/banks`: runs the tests of this folder.
- **Tests:** `src/domain/statement/banks/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
