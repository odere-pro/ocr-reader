---
description: "Recipes: the store of learned recipes and the built-in recipes that ship with the app."
tags: [agents, recipes]
timestamp: 2026-12-12T12:00:00Z
---

# recipes

**Bottom line:** the recipes. A recipe maps the columns of one layout. With a recipe, a file of that layout needs no model call.

## Why

A saved recipe makes the next file of a layout deterministic ([ADR 0003](../../../docs/adr/0003-deterministic-first.md)).

## How

| File | What it holds |
|---|---|
| `builtin/` | The built-in recipes, one folder each |
| `__init__.py` | `load_recipe` and `dump_recipe`: read and write a recipe file |

- **Learned recipes:** they live in `recipes_dir` (`~/.ocr-reader/recipes`, `wiring.ReaderConfig`), not in this folder.
- **Learn rule:** `application/pipeline/transform/stage_transform.py` decides when to save a recipe.
- **Imports:** this folder imports only `domain`.
- **Run:** `uv run pytest src/adapters/recipes`: runs the tests of this folder.
- **Tests:** `src/adapters/recipes/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
