---
description: "Skill ocr-verify: run the checks for the changed files and report in a fixed shape."
tags: [readme, skills]
timestamp: 2026-12-06T22:22:05Z
---

# ocr-verify

Run the matching ocr-reader checks for the changed files and report in a fixed shape.

## Get started

```bash
make check
```

- **Problem:** if a session reports work as done without checks, the next session starts from broken work.
- **Arguments:** `[FILE ...]`. If you give no file, the skill picks checks from the changed files.
- **Claude loads it:** before it reports a task as done, or when a check fails.
- **Test:** `make test skills SKILL=ocr-verify`.

## Folder

```text
ocr-verify/
  SKILL.md                  # what Claude runs
  scripts/qa_fixtures.py    # fixtures vs truth CSV; used by `make test qa` and `make test qa-baseline`
  scripts/select_tests.py   # the tests a change reaches; used by `make test changed` and `make dev verify`
  scripts/slices.py         # production lines for each commit; used by `make dev slice`
  scripts/*_test.py         # their tests
```
