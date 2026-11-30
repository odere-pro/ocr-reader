# ocr-docs

Write ocr-reader Markdown from heading templates and live facts, then lint it.

## Get started

```bash
uv run python .claude/skills/ocr-docs/scripts/style_lint.py README.md
uv run python .claude/skills/ocr-docs/scripts/docs_check.py README.md
```

- **Problem:** docs drift in shape and facts unless a template and a lint hold them.
- **Arguments:** `style_lint.py FILE... [--rules S1,S8] [--allow TERM]`; `docs_check.py FILE...`.
- **Claude loads it:** when editing `README.md`, `docs/`, an ADR, an `AGENTS.md` or a `SKILL.md`.
- **Test:** `make test-skills SKILL=ocr-docs`.

## Folder

```text
ocr-docs/
  SKILL.md                  # what Claude runs
  scripts/style_lint.py     # S1, S2, S4, S5, S8, ADR and SKILL rules
  scripts/docs_check.py     # links, fences, commands, repo paths
  scripts/style_test.py     # tests for both
  templates/                # heading skeletons: readme, guide, agents, adr, skill
```
