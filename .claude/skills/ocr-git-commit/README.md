---
description: "Skill ocr-git-commit: write and lint commit messages, and check a commit range before a push."
tags: [readme, skills]
timestamp: 2026-12-06T22:22:05Z
---

# ocr-git-commit

Write and lint ocr-reader commit messages, and check a commit range before a push.

## Get started

```bash
make dev commit-lint RANGE=main..HEAD
```

- **Problem:** after a push, plan ids, PII and AI trailers in commits are hard to remove.
- **Arguments:** `make dev commit-lint FILE=PATH` or `RANGE=REV..REV`. The script alone takes `--file`, `--range` and `--root`.
- **Claude loads it:** before any git commit, or to check history before a push.
- **Test:** `make test skills SKILL=ocr-git-commit`.

## Folder

```text
ocr-git-commit/
  SKILL.md                    # what Claude runs
  scripts/commit_lint.py      # ocr-reader rules the kit lints do not hold, JSON out
  scripts/commit_lint_test.py # its test
```
