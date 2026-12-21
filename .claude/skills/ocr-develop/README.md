---
description: "Skill ocr-develop: change the code test first, inside the layer rules and the product idea."
tags: [readme, skills]
timestamp: 2026-12-06T22:22:05Z
---

# ocr-develop

Change ocr-reader test first, inside the layer rules, without drifting from the product idea.

## Get started

```bash
uv run python .claude/skills/ocr-develop/scripts/drift.py
```

- **Problem:** small changes add model calls, dependencies or size until the product is a different one.
- **Arguments:** `drift.py [--only NAME ...]`.
- **Claude loads it:** when adding a feature, fixing a defect or refactoring `src/`.
- **Test:** `make test skills SKILL=ocr-develop`.

## Folder

```text
ocr-develop/
  SKILL.md                # the change loop and drift answers
  scripts/drift.py        # checks the code against the AGENTS.md rules
  scripts/drift_test.py   # its test
```
