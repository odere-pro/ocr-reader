---
description: "Domain layer: pure rules and models of a statement, with no I/O and Decimal money."
tags: [agents, domain]
timestamp: 2026-12-12T12:00:00Z
---

# domain

**Bottom line:** the domain layer holds the pure rules and models. It does no I/O and imports no other layer.

## Why

Pure rules are testable without files, models or a network. `tests/test_architecture.py` holds the import rules ([ADR 0002](../../docs/adr/0002-ports-and-adapters.md)).

## How

- **Pure Python and Pydantic only:** never import `application`, `adapters`, `wiring`, `httpx`, `pypdfium2`, `pdfplumber`, `openpyxl`, `sqlite3`, `fastapi`, `mcp`, `uvicorn` or `python_calamine`.
- **No I/O:** never call `open`, `print` or `input`, and never use `.read_text`, `.write_text`, `.read_bytes` or `.write_bytes`.
- **Decimal money:** use `Decimal` for amounts and balances, never `float`. Money keeps at least two decimals and is never rounded.
- **CSV safety:** `export.py` neutralises a leading `=`, `+`, `-`, `@`, tab, carriage return or newline in every string cell. Whitespace, invisible and fullwidth characters do not hide it ([ADR 0004](../../docs/adr/0004-local-only-security.md)).
- **Honest signs (`unsigned.py`):** with no negative amount, row 1 counts in `unverified_signs` unless an opening balance or a written sign proves it. The `signs_verified` gate then fails and `straight_through` stays `False`.
- **Printed balances (`printed_balances.py`):** of repeated balance lines, use the one the oldest or newest row proves. Without a running balance, different lines fail unless all add up. An opening that may be carried never proves a sign.
- **Left out rows (`left_out.py`):** an undated amount without a total label fails `rows_left_out`. So does an unmapped table with dated rows. Printed balances can prove the rows. So can a chain that pending rows read by code continue at the newest end.
- **Accounts (`account_split.py`):** split a bank file only when every page with rows names its account and one currency. Any doubt keeps one report and the failing `multi_account` gate. A gate detail names an account by its place, never by its number.
- **Schema stability:** `report.py` holds `SCHEMA_VERSION = "3.0"`. Change a field only with a new version and new files in `tests/snapshots/` ([ADR 0005](../../docs/adr/0005-output-contract-and-errors.md)).
- **Bank header isolation:** `banks.py` `header_text()` drops table rows and transaction lines. After the last row only codes and labelled facts count. Several IBANs or account numbers without a deciding label give none.
- **Bank files (`statement_codes.py`):** only the account's own IBAN, servicer BIC and the exact OFX sign-on name give the bank, and only when every statement agrees.
- **Size:** 350 lines per module, complexity 10 ([ADR 0007](../../docs/adr/0007-quality-limits-as-tests.md)).
