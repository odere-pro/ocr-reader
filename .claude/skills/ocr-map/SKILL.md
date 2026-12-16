---
name: ocr-map
description: 'Find where code lives in ocr-reader: modules by layer with their line counts, symbols by name, and the file and test to start from for a task. Use when you need to locate code or decide where a change goes.'
argument-hint: '[tree [--layer PREFIX] | symbols TERM [--tests]]'
allowed-tools: Read, Glob, Grep, Bash(uv run python .claude/skills/ocr-map/scripts/map.py*)
---

# ocr-map

One command maps the code. Layers: `domain/` (pure) ← `application/` ← `adapters/`; `wiring.py` joins them.

## Run

```bash
uv run python .claude/skills/ocr-map/scripts/map.py                             # every module: lines
uv run python .claude/skills/ocr-map/scripts/map.py tree --layer adapters/readers
uv run python .claude/skills/ocr-map/scripts/map.py symbols recipe              # path:line kind name
uv run python .claude/skills/ocr-map/scripts/map.py symbols corpus_file --tests # also search tests/
```

## Sample

```text
$ uv run python .claude/skills/ocr-map/scripts/map.py tree --layer adapters/readers
## adapters/readers
camt053.py                    235
detect.py                     100

$ uv run python .claude/skills/ocr-map/scripts/map.py symbols build_service
src/wiring.py:212 def build_service
```

## Task → start here

| Task | Code (`src/`) | Test |
|---|---|---|
| New file format | `adapters/readers/`, `adapters/readers/detect.py` | `src/adapters/readers/tests/test_readers.py`, `tests/corpus/` |
| New bank | `adapters/banks/registry.toml`, `domain/statement/banks/banks.py` | `src/adapters/banks/tests/test_banks.py` |
| Recipe engine | `domain/statement/recipe/recipe.py`, `adapters/recipes/` | `src/adapters/recipes/tests/test_recipes.py` |
| Quality gate | `domain/checks/gates/gates.py`, `domain/tables/document/table_checks.py` | `tests/test_domain.py` |
| Model prompt | `adapters/models/prompts.py` | `src/adapters/models/tests/test_prompt_guardrails.py` |
| Pipeline stage | `application/pipeline/pipeline.py`, `application/stage_*.py` | `tests/test_use_case.py` |
| Output schema | `domain/kernel/report/report.py` | `src/domain/kernel/report/tests/test_contract.py`, `tests/snapshots/` |
| Config field | `wiring.py` (`ReaderConfig`) | `src/adapters/cli/tests/test_cli.py` |
| CLI command | `adapters/cli/app.py` | `src/adapters/cli/tests/test_cli.py` |
| API route | `adapters/api/routes.py` | `src/adapters/api/tests/test_api.py` |
| MCP tool | `adapters/mcp/tools.py` | `src/adapters/mcp/tests/test_mcp.py` |

## Steps

1. **Locate:** pick the task row, or run `symbols TERM`.
2. **Read rules:** before you edit, read the `AGENTS.md` of that layer.
3. **Confirm:** run `map.py tree --layer PREFIX`. It shows the neighbours and their size.

## Never

- **Never import** `adapters/` from `domain/` or `application/` (`tests/test_architecture.py`).
