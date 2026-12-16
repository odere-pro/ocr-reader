---
description: "Recipe: the recipe model that maps one layout, with safe patterns and skip patterns."
tags: [agents, recipe]
timestamp: 2026-12-13T12:00:00Z
---

# recipe

**Bottom line:** the recipe model. A recipe holds the mapping of one layout and the patterns that skip rows.

## Why

A saved recipe makes the next file of a layout deterministic ([ADR 0003](../../../../docs/adr/0003-deterministic-first.md)).

## How

| File | What it holds |
|---|---|
| `recipe.py` | `Recipe`, `RecipeRun` and the output schema |
| `safe_pattern.py` | Check a pattern before it runs |
| `skip_patterns.py` | Patterns that skip rows |

- **Safe patterns:** a pattern from a model runs only after `safe_pattern.py` accepts it.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/domain/statement/recipe`: runs the tests of this folder.
- **Tests:** `src/domain/statement/recipe/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
