---
description: "Skill ocr-facts: print exact facts from the live code in one read-only command."
tags: [readme, skills]
timestamp: 2026-12-06T22:22:05Z
---

# ocr-facts

Exact ocr-reader facts from the live code, in one read-only command.

## Get started

```bash
uv run python .claude/skills/ocr-facts/scripts/facts.py --section cli
```

- **Problem:** if facts come from memory, docs and answers drift from the code.
- **Arguments:** `--section NAME` (repeatable), `--list`, `--strict`.
- **Claude loads it:** when a task names a flag, route, error code or limit.
- **Test:** `make test-skills SKILL=ocr-facts`.

## Folder

```text
ocr-facts/
  SKILL.md                # what Claude runs
  scripts/facts.py        # the fact sheet
  scripts/facts_models.py # the models section: routes, digests, sidecar socket
  scripts/facts_test.py   # its test
```
