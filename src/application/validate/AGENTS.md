---
description: "Validate: check a file against a truth CSV, inspect a file and guard a recipe before use."
tags: [agents, validate]
timestamp: 2026-12-13T12:00:00Z
---

# validate

**Bottom line:** the checks. They validate a parse against a truth file, inspect a file with no model and guard a recipe.

## Why

An owner checks a recipe on a known file before trusting it.

## How

| File | What it holds |
|---|---|
| `validate.py` | Validate a parse against a truth CSV |
| `validate_accounts.py` | Validate each account of a file |
| `account_quality.py` | The gates of one account |
| `inspect.py` | Inspect a file with no model |
| `recipe_guard.py` | Guard a recipe before use |

- **Several accounts (`account_quality.py`):** run every gate once per account.
- **Mapping check:** `validate.py` builds the mapping from the CSV header, so `apply_recipe` gives a result for each account table. The `MappingFailed` branch is a guard that no input reaches, and coverage skips it.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/application/validate`: runs the tests of this folder.
- **Tests:** `src/application/validate/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
