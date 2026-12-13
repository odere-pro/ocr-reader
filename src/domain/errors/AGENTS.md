---
description: "Errors: the error codes of a failed parse and the rule that a model must be local."
tags: [agents, errors]
timestamp: 2026-12-13T12:00:00Z
---

# errors

**Bottom line:** the error codes. A bad document gives a `ParseResult` with `status="failed"` and one stable `error_code` from here.

## Why

Callers act on the code, not on the text. Only a misconfiguration raises ([ADR 0005](../../../docs/adr/0005-output-contract-and-errors.md)).

## How

| File | What it holds |
|---|---|
| `errors.py` | The error classes, their codes and `classify` |
| `local_model.py` | `require_local_model`: refuse a cloud model name |

- **Stable codes:** never rename a code. `docs/errors.md` lists each code with its exit code and HTTP status.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/domain/errors`: runs the tests of this folder.
- **Tests:** `src/domain/errors/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
