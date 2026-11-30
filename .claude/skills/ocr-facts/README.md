# ocr-facts

Exact ocr-reader facts from the live code, in one read-only command.

## Get started

```bash
uv run python .claude/skills/ocr-facts/scripts/facts.py --section cli
```

- **Problem:** docs and answers drift from the code when facts come from memory.
- **Arguments:** `--section NAME` (repeatable), `--list`, `--strict`.
- **Claude loads it:** when a task names a flag, route, error code or limit.
- **Test:** `make test-skills SKILL=ocr-facts`.

## Folder

```text
ocr-facts/
  SKILL.md                # what Claude runs
  scripts/facts.py        # the fact sheet
  scripts/facts_test.py   # its test
```
