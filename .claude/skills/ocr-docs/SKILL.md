---
name: ocr-docs
description: 'Write or fix ocr-reader Markdown from heading templates and live facts, then lint it (S1-S8, links, paths). Use when editing README.md, docs/, ADRs, AGENTS.md, SKILL.md files or ocr-reader.toml.example.'
argument-hint: '[FILE.md ...]'
allowed-tools: Read, Write, Edit, Glob, Grep, Bash(uv run python .claude/skills/ocr-docs/scripts/*), Bash(uv run python .claude/skills/ocr-facts/scripts/*)
---

# ocr-docs

Copy the headings of the template. Fill them with facts. Lint until the scripts print 0. Rules: `docs/STYLE.md`.

## Run

```bash
uv run python .claude/skills/ocr-docs/scripts/style_lint.py FILE.md                 # S2 S4 S5 S8 ADR SKILL; --rules S2,S8; --allow TERM
uv run python .claude/skills/ocr-docs/scripts/docs_check.py FILE.md                 # ocr-reader commands, repo paths
```

## Sample

```text
docs/x.md:7: S2 prose block of 4 lines (max 3), use a list
1 findings in 1 files                    # exit 1; clean: "0 findings in 1 files"
docs/x.md:3: D4 path 'docs/missing.md' does not exist
1 problems in 1 files                    # exit 1; clean: "0 problems in 1 files"
```

## File map

| File | Template | Facts (`facts.py --section`) |
|---|---|---|
| `README.md` | `templates/readme.md` | `version`, `cli`, `api`, `mcp` |
| `docs/interfaces.md`, `docs/cli.md`, `docs/errors.md`, `docs/architecture.md` | `templates/guide.md` | `api`, `mcp`, `cli`, `errors`, `modules`, plus `tests/test_architecture.py` |
| `docs/models.md`, `docs/limits.md`, `docs/servers.md` | `templates/guide.md` | `config`; for limits also the tests each row names |
| `docs/security.md`, `docs/container.md`, `docs/budget-buddy.md` | `templates/guide.md` | `limits`, `docker/`, `src/adapters/container/`, `src/adapters/worker/` |
| `samples/README.md` | `templates/guide.md` | `samples/`, `tests/corpus/MANIFEST.json` |
| `ocr-reader.toml.example` | — | `config` |
| `AGENTS.md` files | `templates/agents.md` | `make`, `modules`, the code the file cites |
| `docs/adr/NNNN-*.md` | `templates/adr.md` | none: no project specifics |
| `.claude/skills/*/SKILL.md` | `templates/skill.md` | the skill's own script output |

## Self-check (the lint cannot)

| Rule | Check |
|---|---|
| S3 | Every bullet starts with a bold label, a command bullet with its command. |
| S6 | Grep finds no `careful`, `where possible`, `should`, `etc.`. |
| S7 | Headings equal the template's, in order. |

## Steps

1. **Facts:** read the template. Run `facts.py` for the sections in the map.
2. **Write:** copy the headings from the template. Take every name and number from the facts output.
3. **Lint:** run both scripts. Fix the lines that they list. Run them again. Do at most two rounds.
4. **Report:** give the result of the self-check table and each line that still fails.

## Never

- **Never take a fact** from memory or an old doc. If the code and a doc differ, the code is correct.
- **Never add** `<!-- style-lint: off -->` to hide a finding.
