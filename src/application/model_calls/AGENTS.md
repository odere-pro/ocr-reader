---
description: "Model calls: the two model tasks, the fences on untrusted text and the provenance of each call."
tags: [agents, model_calls]
timestamp: 2026-12-13T12:00:00Z
---

# model_calls

**Bottom line:** the model tasks. Only bank identification and recipe drafting call the text model, and code checks each answer.

## Why

A model answer is a proposal until code checks it ([ADR 0003](../../../docs/adr/0003-deterministic-first.md)).

## How

| File | What it holds |
|---|---|
| `agents.py` | Recipe drafting |
| `bank_id.py` | Bank identification |
| `model_calls.py` | Time, count and audit each call |
| `provenance.py` | Record where each answer came from |
| `untrusted.py` | Mask and fence untrusted text |

- **Bounded tasks:** every call uses a JSON schema. `untrusted.py` masks the text and fences it in `<untrusted_*>` tags. Code checks each answer.
- **Revisions:** bank identification allows one revision. Recipe drafting allows `max_recipe_revisions = 2` (`application/ports/settings.py`).
- **Temperature:** keep it at 0, the provider default in `adapters/models/__init__.py`.
- **Re-exports:** `agents.py` re-exports names of `bank_id.py` and `untrusted.py`, so other modules and tests import them from `agents`. Ruff `F401` is off on those imports.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/application/model_calls`: runs the tests of this folder.
- **Tests:** `src/application/model_calls/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
