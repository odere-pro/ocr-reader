---
description: "Skill ocr-docs: write Markdown from heading templates and live facts, then lint it."
tags: [readme, skills]
timestamp: 2026-12-06T22:22:05Z
---

# ocr-docs

Write ocr-reader Markdown from heading templates and live facts, then lint it.

## Get started

```bash
uv run python .claude/skills/ocr-docs/scripts/style_lint.py README.md
uv run python .claude/skills/ocr-docs/scripts/docs_check.py README.md
```

- **Problem:** without a template and a lint, docs drift in shape and in facts.
- **Arguments:** `style_lint.py FILE... [--rules S2,S8] [--allow TERM]`; `docs_check.py FILE...`.
- **Claude loads it:** when it edits `README.md`, `docs/`, an ADR, an `AGENTS.md` or a `SKILL.md`.
- **Test:** `make test-skills SKILL=ocr-docs`.

## Folder

```text
ocr-docs/
  SKILL.md                  # what Claude runs
  scripts/style_lint.py     # S2, S4, S5, S8, ADR and SKILL rules
  scripts/docs_check.py     # ocr-reader commands, repo paths
  scripts/style_test.py     # tests for both
  templates/                # heading skeletons: readme, guide, agents, adr, skill
```
