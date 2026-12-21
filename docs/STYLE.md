---
description: "Writing style of every Markdown file: the rules S1 to S8, the limits and the templates."
tags: [spec, docs]
timestamp: 2026-12-01T01:03:13Z
---

<!-- style-lint: off S8 -->
# Writing style: Gemini Neo

This file is the full guide for every Markdown file in this repo. Rule 6 of the root `AGENTS.md` points every session here.

## Quickstart
```bash
uv run python .claude/skills/ocr-docs/scripts/style_lint.py README.md docs/STYLE.md
uv run python .claude/skills/ocr-docs/scripts/docs_check.py README.md docs/STYLE.md
```

- **Style lint:** checks S2, S4, S5, S8, the ADR rule and the SKILL rule. The kit lint `devkit_lints.lint_style` checks S1. Prints `path:line: Sx message`, exits 1 on any finding.
- **Docs check:** checks `ocr-reader` commands and repo paths. Prints `path:line: Dx message`. The kit lint `devkit_lints.lint_links` checks links, fences, make targets and Python modules.
- **Options:** `--rules S2,S8` runs a subset. `--allow TERM` lets one stale term through.
- **Turn a rule off:** put `<!-- style-lint: off S8 -->` anywhere in the file. Use it only for files that list stale terms on purpose.
- **Fix loop:** run, fix the listed lines, rerun. Stop after two rounds and report what is left.

## Source
- **Templates:** `.claude/skills/ocr-docs/templates/`, one heading template per file type.
- **Copy the style, never the facts:** every fact comes from the code. Delete any claim the code does not confirm.

## The rules
### S1: short sentences
Limit: 25 words per sentence, outside code and tables. A link counts as its text. An inline code span counts as one word.

- **Bad:** `The recipe engine reads the TOML file, applies the column mapping, skips the preamble rows, converts every date and amount, and then hands the rows to the gates.`
- **Good:** The recipe engine reads the TOML file. It maps columns, skips preamble rows, and converts dates and amounts. The gates check the rows.

### S2: lists over prose
Limit: no prose block over 3 lines. Use bullets for parallel facts and a small table for comparisons.

- **Bad:** `Four lines of running text, one more fact on each line.`
- **Good:** A bullet per fact, each starting with a bold label.

### S3: bold lead-in
Start each bullet with a bold label, then the fact. A command bullet starts with the command. A sub-bullet sits under a bold label. A reviewer checks this rule.

- **Bad:** `- We never call a model for CSV files.`
- **Good:** `- **Deterministic first:** never call a model for CSV.`

### S4: quickstart first
The first fenced code block starts within the first 40 lines after the YAML frontmatter. A `README.md` must have one. Other guides need one only if they show commands. S4 skips `docs/adr/`.

- **Bad:** Three screens of background, then the install command.
- **Good:** Title, summary line, then the commands.

### S5: one topic per file
Line caps by file. The lint counts every line after the YAML frontmatter.

| File | Cap |
|---|---|
| `README.md` | 150 |
| AGENTS.md (the root one holds the context layer table: 60) | 40 |
| `docs/adr/*.md` | 60 |
| `.claude/skills/*/SKILL.md` | 60 |
| other `docs/**/*.md` | 120 |

- **Bad:** One guide that covers models, architecture and the API.
- **Good:** One file per topic, linked from the README.

### S6: exact rules
Use imperatives with real names, paths and values. A reviewer checks this rule.

- **Bad:** Be careful with model settings where possible.
- **Good:** Keep `temperature` at 0 and `num_ctx` at 8192.

### S7: same shape
Copy the headings and their order from the template for that file type (see Heading skeletons). A reviewer checks this rule.

- **Bad:** An AGENTS.md with the sections in a new order and new names.
- **Good:** The sections of `templates/agents.md`, in that order.

### S8: no stale names
Use only names that exist in the code today. The lint flags these terms, case-insensitive, also inside code. The off directive in this file lets the list through.

- **Terms:** listed below. The word `planned` counts too.
- **Exempt:** a git-history reference, written as `git show <sha>:<path>`.
```text
text_model  vision_model  vision_fallback  v1.1  profiles.toml  profiles_dir
ocr_bench  benchmarks/  docs/experiments/  ocr_reader.devtools  devtools/
annual report  BoundedSemaphore  create_mcp_server  planned
```

- **Bad:** `Set text_model to qwen3.5:latest.`
- **Good:** Name the setting that exists in `src/` today. Confirm it with `grep`.

## Task files
Frame every task for another model or engineer the same way.

- **Action:** one sentence. What changes, in which file.
- **Find:** the exact old text, when editing.
- **Replace with:** the exact new text.
- **Write:** the full content, when creating a file.
- **Problem tables:** problem, why it hurts, required action.
- **Checklist last:** end with a verification checklist of commands and the results that they must give.

## Heading skeletons
Keep the headings and their order.

| File | Template in `.claude/skills/ocr-docs/templates/` |
|---|---|
| `README.md` | `readme.md` |
| Guide in `docs/` | `guide.md` |
| AGENTS.md | `agents.md` |
| ADR | `adr.md` (Nygard) |
| `SKILL.md` | `skill.md` |

- **ADR shape:** Status is one line, `Proposed (YYYY-MM-DD)` or `Accepted (YYYY-MM-DD)`. Context, Decision and Consequences hold bold-led bullets. Decision bullets say "we will". An optional last section, `## Enforcement`, holds one table: Rule | Gate | Fails when.
- **ADR content:** no repo paths, symbols, flags, configuration keys, commit SHAs or tunable values. ADRs are exempt from S6 names. The lint (`ADR` rule) checks paths, line and git references. A reviewer checks the rest. Only the Enforcement table names repo paths: a test as `path::test_name` or a make target. `tests/test_patterns_doc.py` checks that each gate exists.
- **Skill shape:** `description` says what the skill does, then "Use when", "Use before" or "Use for". Keep it to 250 characters or fewer.
- **Skill body:** Run, Sample, Steps, Never, plus a table section the task needs. Scripts live in the skill's `scripts/`. An AGENTS.md has Commands only if its folder has its own.
- **Skill calls:** Claude and a person both start every skill. Never set `disable-model-invocation: true` or `user-invocable: false`; add an `argument-hint`. The `SKILL` lint rule checks this.

## Review
- **Lint covers:** S1 (kit `lint_style`), S2, S4, S5, S8, ADR, SKILL.
- **STE gate:** `tests/test_docs_style.py` runs the kit STE check on every Markdown file at `[lints] ste_level` in `devkit.toml`. `make check` runs it. Add a new abbreviation or project word to `docs/glossary.md` and to `devkit.toml`.
- **Self-check covers:** S3, S6, S7. Quote each failing line.
- **Self-check S3:** every bullet in a list starts with a bold label.
- **Self-check S6:** search for "careful", "where possible" and the modal verbs. Replace each with a name or value.
- **Self-check S7:** diff the headings against the template for that file.
