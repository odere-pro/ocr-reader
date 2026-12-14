---
description: "Skill ocr-map: find where code lives and where a change goes."
tags: [readme, skills]
timestamp: 2026-12-06T22:22:05Z
---

# ocr-map

Find where ocr-reader code lives and where a change goes.

## Get started

```bash
uv run python .claude/skills/ocr-map/scripts/map.py symbols recipe
```

- **Problem:** a grep over 3 layers of code takes time and can put a change in the wrong layer.
- **Arguments:** `[tree] [--layer PREFIX]`; `symbols TERM [--tests]`.
- **Claude loads it:** when it must locate code or pick the file for a change.
- **Test:** `make test-skills SKILL=ocr-map`.

## Folder

```text
ocr-map/
  SKILL.md              # what Claude runs
  scripts/map.py        # module tree and symbol finder
  scripts/map_test.py   # its test
```
