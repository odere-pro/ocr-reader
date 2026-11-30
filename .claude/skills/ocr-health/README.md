# ocr-health

Check that ocr-reader is stable across runs and within its time budgets.

## Get started

```bash
make qa
uv run python .claude/skills/ocr-health/scripts/bench.py
```

- **Problem:** flaky results and slow parses creep in without a repeatable check.
- **Arguments:** `bench.py [--runs N] [--budget-ms MS] [--dir DIR]`.
- **Claude loads it:** before a release, after a refactor, or when asked about stability or speed.
- **Test:** `make test-skills SKILL=ocr-health`.

## Folder

```text
ocr-health/
  SKILL.md                # checks and budgets
  scripts/bench.py        # model-free parse timing per corpus file
  scripts/bench_test.py   # its test
```
