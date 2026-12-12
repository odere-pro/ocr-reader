---
description: "Application layer: the use cases, the pipeline stages and the ports."
tags: [agents, application]
timestamp: 2026-12-12T12:00:00Z
---

# application

**Bottom line:** the application layer runs one parse through the pipeline stages. It depends only on `domain/` and the Protocols in `ports.py`.

## Why

The use cases stay the same for each interface and each adapter ([ADR 0002](../../docs/adr/0002-ports-and-adapters.md), [ADR 0003](../../docs/adr/0003-deterministic-first.md), [ADR 0006](../../docs/adr/0006-one-service-three-interfaces.md)).

## How

- **No adapter imports:** depend only on `domain/` and the Protocols in `ports.py`.
- **Bytes and text, not paths:** use cases never read paths from untrusted options. Pass `expected_csv_text: str`, never a `Path`.
- **Split pipeline:** keep `pipeline.py` (`ParseStatementService`), `stage_extract.py`, `stage_transform.py` and `stage_export.py` separate. Do not grow one orchestrator.
- **Bounded model tasks (`agents.py`, `bank_id.py`):**
  - Only two tasks call the text model: bank identification and recipe drafting.
  - Every call is JSON-schema constrained, masked, fenced in `<untrusted_*>` tags and verified by code.
  - Bank identification allows one revision. Recipe drafting allows `max_recipe_revisions = 2` (`settings.py`).
  - Keep `temperature` at 0 (the provider default in `adapters/models/__init__.py`).
- **Learn only clean recipes (`stage_transform.py`):** save a recipe only when every gate passed and the method is `alias` or `model`. The bank needs a name and `bank.confidence >= ACCEPT`. Never from a bank file. Also require 3 or more rows, empty `parse_errors`, a balance check for a model mapping, and both learn flags on.
- **One repair re-read (`stage_transform.py`, `stage_extract.py`):** re-read a flagged page once, a scanned page at `retry_dpi`. Keep the retry only if its problems strictly drop. Drop a text-layer number warning only for a money cell the balance chain proves (`domain/chain_proof.py`); dates, references and unproven rows keep it.
- **Image repair for text pages:** a repair re-read of a text-layer page reads the image, not the text layer.
- **Several accounts (`account_runs.py`, `account_quality.py`):** run the recipe and every gate once per account. Merge the results only there. Never learn a recipe from such a file.
- **Size:** 350 lines per module, complexity 10 ([ADR 0007](../../docs/adr/0007-quality-limits-as-tests.md)).
