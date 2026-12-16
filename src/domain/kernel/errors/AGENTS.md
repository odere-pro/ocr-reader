---
description: "Errors: the error codes of a failed parse and the rule that a model must be local."
tags: [agents, errors]
timestamp: 2026-12-13T12:00:00Z
---

# errors

**Bottom line:** the error codes. A bad document gives a `ParseResult` with `status="failed"` and one stable `error_code` from here.

## Why

Callers act on the code, not on the text. Only a misconfiguration raises ([ADR 0005](../../../../docs/adr/0005-output-contract-and-errors.md)).

## How

| File | What it holds |
|---|---|
| `codes.py` | `Code`, the closed list of error codes, and `FAULT_GROUPS` |
| `errors.py` | The error classes, `ERROR_SPECS` (hint and retry advice) and `classify` |
| `local_model.py` | `require_local_model`: refuse a cloud model name |

- **Stable codes:** never rename a code. `docs/errors.md` lists each code with its group, exit code and HTTP status.
- **No transport facts:** the domain keeps no exit code and no HTTP status. `adapters/cli/exits.py::EXIT_CODES` and `adapters/api/status.py::HTTP_STATUS` map each `Code`. MCP sends no status number, so it has no table.
- **One group per code:** each `Code` is in exactly one group of `FAULT_GROUPS`. A new code needs a group and a row in each table, or the tests fail.
- **No code strings:** code outside this folder and the tests uses `Code` members, never the code string. `LITERAL_SKIPS` in `src/domain/kernel/errors/tests/test_codes.py` is empty. The `codes.py` file of each `src/ops/` module holds its own code strings, and the test skips it. No code value is a plain word with another use in `src/`.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/domain/kernel/errors`: runs the tests of this folder.
- **Tests:** `src/domain/kernel/errors/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
