---
description: "Banks: the bank registry in TOML that names each known bank and its codes."
tags: [agents, banks]
timestamp: 2026-12-12T12:00:00Z
---

# banks

**Bottom line:** the bank registry. `registry.toml` lists the known banks, and `TomlBankRegistry` reads it for the pipeline.

## Why

Code finds the bank from codes in the file before the pipeline asks a model ([ADR 0003](../../../docs/adr/0003-deterministic-first.md)).

## How

| File | What it holds |
|---|---|
| `registry.toml` | The known banks and their codes |
| `toml_registry.py` | `TomlBankRegistry`: loads and checks the registry |

- **Keys:** the registry keys are in [docs/configuration.md](../../../docs/configuration.md#bank-registry-keys).
- **Imports:** this folder imports only `domain`.
- **Run:** `uv run pytest src/adapters/banks`: runs the tests of this folder.
- **Tests:** `src/adapters/banks/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
