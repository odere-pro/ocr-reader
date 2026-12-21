---
name: ocr-develop
description: 'Make a change to ocr-reader the house way, test first, inside the layer rules, and check it has not drifted from the product idea. Use when adding a feature, fixing a bug or refactoring code in src/.'
argument-hint: '[what to change]'
allowed-tools: Read, Write, Edit, Glob, Grep, Bash(uv run python .claude/skills/*), Bash(uv run pytest *), Bash(uv run ruff *), Bash(uv run pyright*), Bash(make test *), Bash(make check), Bash(make dev format)
---

# ocr-develop

**Idea:** any bank statement file → one verified `StatementReport` + CSV, offline on an M1, deterministic first.

## Run

```bash
uv run python .claude/skills/ocr-map/scripts/map.py symbols TERM        # where the change goes
uv run pytest -q -p no:cacheprovider tests/test_X.py -k NAME            # the new test fails first
make test fast                                                           # stops at first failure, no model
uv run python .claude/skills/ocr-develop/scripts/drift.py               # still the same product?
make check                                                               # tests with coverage, ruff, pyright, kit lints
```

## Sample

```text
$ uv run python .claude/skills/ocr-develop/scripts/drift.py
PASS m1-budget num_ctx=8192 model=qwen3.5:latest max_concurrent_model_calls=1
PASS local-only allowed_model_hosts=['127.0.0.1', '::1', 'localhost']
PASS model-free-readers camt053.py, mt940.py, ofx.py import no model client
PASS module-size largest src/application/pipeline/pipeline.py=350 (max 350)
PASS schema-version code=3.0 AGENTS.md=3.0
PASS composition-root only src/wiring.py builds the service
PASS runtime-deps 10 runtime dependencies, as expected
0 failed of 7
```

## The loop

| Step | Do | Done when |
|---|---|---|
| 1 Locate | `ocr-map` skill; read that layer's `AGENTS.md` | you name the file and the test |
| 2 Test | add a failing test with a `tests/corpus/` file or a fake port | it fails for the right reason |
| 3 Change | smallest code change in one layer | the test passes |
| 4 Guard | `drift.py`, `make check` | both exit 0 |
| 5 Docs | `ocr-docs` skill for any doc that names what changed | lint prints 0 |

## Drift answers

| FAIL | Means | Do |
|---|---|---|
| `m1-budget`, `local-only` | a model setting left the M1 or local budget | revert the default |
| `model-free-readers` | a deterministic format reaches a model | move the model call out |
| `module-size` | a module is over 350 lines | split it by job |
| `runtime-deps` | a runtime dependency was added or removed | use an extra, or write a decision record |
| `schema-version` | report schema and `AGENTS.md` disagree | bump with new `tests/snapshots/` |

## Never

- **Never add** a model call if a rule or a recipe can do the job.
- **Never edit** the values that `drift.py` expects without a record in `docs/adr/`.
