# ocr-git-commit

Write and lint ocr-reader commit messages, and check a commit range before a push.

## Get started

```bash
uv run python .claude/skills/ocr-git-commit/scripts/commit_lint.py --range main..HEAD
```

- **Problem:** plan ids, PII and AI trailers in commits are hard to remove once pushed.
- **Arguments:** `--file PATH` (or `-` for stdin) or `--range REV..REV`; `--root PATH` for another checkout.
- **Claude loads it:** before any git commit, or to check history before a push.
- **Test:** `make test-skills SKILL=ocr-git-commit`.

## Folder

```text
ocr-git-commit/
  SKILL.md                    # what Claude runs
  scripts/commit_lint.py      # message and range lint, JSON out
  scripts/commit_lint_test.py # its test
```
