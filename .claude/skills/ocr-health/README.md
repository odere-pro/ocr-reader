---
description: "Skill ocr-health: check that the suite is stable across runs and in its time budgets."
tags: [readme, skills]
timestamp: 2026-12-06T22:22:05Z
---

# ocr-health

Check that ocr-reader is stable across runs and within its time budgets.

## Get started

```bash
make test qa
uv run python .claude/skills/ocr-health/scripts/bench.py
```

- **Problem:** without a repeatable check, unstable results and slow parses get into the project.
- **Arguments:** `bench.py [--runs N] [--budget-ms MS] [--dir DIR]`.
- **Claude loads it:** before a release, after a refactor, or when the user asks about stability or speed.
- **Test:** `make test skills SKILL=ocr-health`.

## Folder

```text
ocr-health/
  SKILL.md                # checks and budgets
  scripts/bench.py        # model-free parse timing per corpus file
  scripts/bench_test.py   # its test
```
