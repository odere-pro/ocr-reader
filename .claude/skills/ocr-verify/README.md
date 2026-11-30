# ocr-verify

Run the right ocr-reader checks for the changed files and report in a fixed shape.

## Get started

```bash
make check
```

- **Problem:** work reported as done without checks breaks the next session.
- **Arguments:** `[FILE ...]`; without one, the skill picks checks from the changed files.
- **Claude loads it:** before it reports a task as done, or when a check fails.

## Folder

```text
ocr-verify/
  SKILL.md                  # what Claude runs
  scripts/qa_fixtures.py    # fixtures vs truth CSV; used by `make qa` and `make qa-baseline`
```
