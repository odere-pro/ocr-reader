---
name: ocr-verify
description: 'Run the ocr-reader checks (ruff, pytest, doc lint, fixture QA) on the files you changed and report in a fixed shape. Use before you report a task as done, or when a ruff, pytest or doc check fails.'
argument-hint: '[FILE ...]'
allowed-tools: Read, Glob, Grep, Bash(uv run ruff *), Bash(uv run pytest *), Bash(uv run pyright*), Bash(uv run python .claude/skills/*), Bash(make test *), Bash(make lint all), Bash(make check), Bash(make test qa)
---

# ocr-verify

Prove the work before you report it. Run the checks for your files. Fix each failure. Run the checks again.

## Run

```bash
uv run ruff check FILE.py
uv run ruff format --check FILE.py
uv run pytest -q -p no:cacheprovider tests/test_X.py
uv run python .claude/skills/ocr-docs/scripts/style_lint.py FILE.md
uv run python .claude/skills/ocr-verify/scripts/qa_fixtures.py --dir tests/corpus --baseline tests/fixtures.baseline
make dev verify BASE=main   # ruff on the changed Python files, then the tests that the change reaches
make check     # full: pytest with the core (90%) and adapter (92%) coverage gates, ruff, pyright, then the structure, code and context lints
```

## Which check

| Changed files | Checks |
|---|---|
| `src/**/*.py` | `ruff check`, `ruff format --check`, the matching `tests/test_*.py` |
| `tests/test_*.py` | `pytest -q -p no:cacheprovider` on that file |
| A skill's `scripts/` | `make test skills SKILL=ocr-map`, with that skill's name |
| `src/adapters/readers/**` | also `qa_fixtures.py` against `tests/fixtures.baseline` |
| `*.md` | `style_lint.py`, `docs_check.py`, then `make lint kit` for `lint_style` and `lint_links` |
| Any change on a branch | `make dev verify BASE=main` first, for fast feedback |
| Many files, or before a commit | `make check` |

## Sample

```text
$ uv run python .claude/skills/ocr-verify/scripts/qa_fixtures.py --dir tests/corpus --baseline tests/fixtures.baseline
direction_tab.txt exit=0 status=ok accuracy=1.0 rows=46
eurobank_debit_credit.csv exit=0 status=ok accuracy=1.0 rows=46
```

## Reply shape

```markdown
- **Files changed:** /abs/path/a.py, /abs/path/b.md
- **Checks run:** `uv run ruff check a.py` → pass; `uv run pytest -q tests/test_a.py` → fail
- **Not done:** tests/test_a.py::test_x — AssertionError: 3 != 4
```

## Steps

1. **Run:** run the checks of the table rows that match your files.
2. **Fix:** read only the failing lines. Fix the cause. Run the same check again.
3. **Stop:** stop after two rounds. Put the raw failing lines under **Not done**.
4. **Reply:** reply in the shape above, in 150 words or fewer.

## Never

- **Never weaken** a test or a baseline to make it pass.
- **Never add** a bare `# noqa` or a file-wide `ruff` exception.
