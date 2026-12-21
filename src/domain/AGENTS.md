---
description: "Domain layer: the feature root of the pure rules and models, with no I/O and no other layer."
tags: [agents, domain]
timestamp: 2026-12-12T12:00:00Z
---

# domain

**Bottom line:** the domain features sit in four groups. A group imports only its own rank and lower ranks. Each feature has its own `AGENTS.md`, `TODO.md` and tests. The rules below hold for every domain feature.

## Why

Pure rules are testable without files, models or a network ([ADR 0002](../../docs/adr/0002-ports-and-adapters.md), [ADR 0013](../../docs/adr/0013-feature-folders.md)).

## How

| Rank | Group | Features | Imports at load time |
|---|---|---|---|
| 0 | [kernel/](kernel/AGENTS.md) | `report`, `errors`, `audit`, `values` | `kernel` only |
| 1 | [tables/](tables/AGENTS.md) | `document`, `mapping` | `kernel`, `tables` |
| 2 | [statement/](statement/AGENTS.md) | `normalise`, `recipe`, `banks` | `kernel`, `tables`, `statement` |
| 3 | [checks/](checks/AGENTS.md) | `gates`, `export` | all groups |

- **Pure Python and Pydantic only:** never import `application`, `adapters`, `wiring`, `httpx`, `pypdfium2`, `pdfplumber`, `openpyxl`, `sqlite3`, `fastapi`, `mcp`, `uvicorn` or `python_calamine`.
- **No I/O:** never call `open`, `print` or `input`, and never use `.read_text`, `.write_text`, `.read_bytes` or `.write_bytes`.
- **Imports:** import another feature by its package name, as `from domain.kernel.report import StatementReport`. Inside a feature, import the inner module, as `from domain.kernel.report.run_info import ...`.
- **Re-exports:** a feature `__init__.py` lists in `__all__` the names that other features import. Add a name there when another feature needs it.
- **Unicode signs and spaces:** `values`, `gates`, `document` and `mapping` read the Unicode minus, dash and space variants on purpose. Ruff `RUF001` is off on those lines.
- **Checks:** `tests/test_architecture.py` holds the import rules and the rule that core features have no import cycle. `tests/test_public_names.py` holds the public-name rule. The import contracts of `make lint layers` keep the rank order of the domain groups.
