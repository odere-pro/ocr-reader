---
description: "Skill ocr-eval: run the evals through make and read the verdict from eval/RESULTS.md."
tags: [readme, skills]
timestamp: 2026-12-20T12:00:00Z
---

# ocr-eval

Run the ocr-reader evals through `make` and read the verdict from `eval/RESULTS.md`.

## Get started

```bash
uv run python .claude/skills/ocr-eval/scripts/evals.py results
```

- **Problem:** if an agent reads the full results file, it spends context and can miss a failed threshold.
- **Arguments:** `run`, `compare`, `hash` or `results`. `--dry-run` prints the `make` command only.
- **Claude loads it:** after a change to a prompt, a model or the eval cases.
- **Test:** `make test skills SKILL=ocr-eval`.

## Folder

```text
ocr-eval/
  SKILL.md                # what Claude runs
  scripts/evals.py        # the make commands and the results reader
  scripts/evals_test.py   # its test
```
