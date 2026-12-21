---
description: "Gates: the quality gates of a report, the input quality checks and the balance chain proof."
tags: [agents, gates]
timestamp: 2026-12-13T12:00:00Z
---

# gates

**Bottom line:** the quality gates. Each gate passes or fails, and a report goes straight through only when every gate passes.

## Why

Code checks each result before a person trusts it ([ADR 0003](../../../../docs/adr/0003-deterministic-first.md)).

## How

| File | What it holds |
|---|---|
| `gates.py` | The gates and `straight_through` |
| `input_quality.py` | Checks on the input pages |
| `chain_proof.py` | Prove money cells by the balance chain |

- **Bands:** the band and vote helpers without a mapping sit in `domain.tables.document` (`bands.py`). `vote_problems` and `zoom_diffs` stay here. They read a `ColumnMapping`, and `document` must not import `mapping`.
- **Proof:** a text-layer number warning goes away only for a money cell that the balance chain proves.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/domain/checks/gates`: runs the tests of this folder.
- **Tests:** `src/domain/checks/gates/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
