---
description: "Skill ocr-meta: read-only queries over run stats, system limits and golden files."
tags: [readme, skills]
timestamp: 2026-12-06T22:22:05Z
---

# ocr-meta

Read-only queries over ocr-reader run stats, system limits and golden files.

## Get started

```bash
uv run python .claude/skills/ocr-meta/scripts/meta.py runs -n 10
```

- **Problem:** if nobody can query run stats and limits, people measure them again.
- **Arguments:** `[--db PATH] runs|errors|banks|models|sql|limits|cassettes`.
- **Claude loads it:** for "how did runs go", "which limits", "which errors", "cassettes".
- **Test:** `make test skills SKILL=ocr-meta`.

## Folder

```text
ocr-meta/
  SKILL.md               # what Claude runs
  scripts/meta.py        # the query tool; also `make dev meta ARGS="runs"`
  scripts/meta_test.py   # its test
```
