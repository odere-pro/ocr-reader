---
description: "Domain layer: the feature root of the pure rules and models, with no I/O and no other layer."
tags: [agents, domain]
timestamp: 2026-12-12T12:00:00Z
---

# domain

**Bottom line:** each folder here is one domain feature with its own `AGENTS.md`, `TODO.md` and tests. The rules below hold for every domain feature.

## Why

Pure rules are testable without files, models or a network ([ADR 0002](../../docs/adr/0002-ports-and-adapters.md), [ADR 0013](../../docs/adr/0013-feature-folders.md)).

## How

| Feature | What it does | Imports at load time |
|---|---|---|
| [report/](report/AGENTS.md) | The report model and its schema version | none |
| [errors/](errors/AGENTS.md) | Error codes and the local-model rule | none |
| [audit/](audit/AGENTS.md) | The audit event of a model call | none |
| [values/](values/AGENTS.md) | Money, dates and account ids from text | `report` |
| [document/](document/AGENTS.md) | Pages, tables, table checks and reading votes | none |
| [mapping/](mapping/AGENTS.md) | The column mapping and the table layout | `document`, `values` |
| [normalise/](normalise/AGENTS.md) | Rows to transactions: signs, balances, left out rows | `document`, `mapping`, `report`, `values` |
| [recipe/](recipe/AGENTS.md) | The recipe model and its safe patterns | `document`, `mapping`, `normalise`, `report`, `values` |
| [banks/](banks/AGENTS.md) | Bank rules, statement codes and the account split | `document`, `mapping`, `report`, `values` |
| [gates/](gates/AGENTS.md) | Quality gates and the balance chain proof | `banks`, `document`, `mapping`, `normalise`, `recipe`, `report` |
| [export/](export/AGENTS.md) | The safe CSV and the compare to a truth file | `report`, `values` |

- **Pure Python and Pydantic only:** never import `application`, `adapters`, `wiring`, `httpx`, `pypdfium2`, `pdfplumber`, `openpyxl`, `sqlite3`, `fastapi`, `mcp`, `uvicorn` or `python_calamine`.
- **No I/O:** never call `open`, `print` or `input`, and never use `.read_text`, `.write_text`, `.read_bytes` or `.write_bytes`.
- **Imports:** import another feature by its package name, as `from domain.report import StatementReport`. Inside a feature, import the inner module, as `from domain.report.run_info import ...`.
- **Re-exports:** a feature `__init__.py` lists in `__all__` the names that other features import. Add a name there when another feature needs it.
- **Unicode signs and spaces:** `values`, `gates`, `document` and `mapping` read the Unicode minus, dash and space variants on purpose. Ruff `RUF001` is off on those lines.
- **Checks:** `tests/test_architecture.py` holds the import rules and the rule that core features have no import cycle.
