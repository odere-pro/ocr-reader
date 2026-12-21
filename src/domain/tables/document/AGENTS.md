---
description: "Document: the pages and tables that a reader makes, and the checks and votes on table text."
tags: [agents, document]
timestamp: 2026-12-13T12:00:00Z
---

# document

**Bottom line:** the document model. A reader gives a `Document` of pages and tables, and the checks here judge the table text.

## Why

The pipeline works on one shape for every file format.

## How

| File | What it holds |
|---|---|
| `document.py` | `Document`, `DocPage`, `SourceTable` |
| `markdown_tables.py` | Parse Markdown tables |
| `table_checks.py` | Checks on table text |
| `reading_vote.py` | Compare the readings of a page cell by cell; a text cell keeps the page value, a value date takes the strict majority |
| `bands.py` | Debug keys of the zoomed bands and votes, band tables, `TXN_DATE` and `TXN_AMOUNT` |

- **One shape:** every reader returns a `Document`. Do not add a format-specific field.
- **No mapping:** import no other domain feature. A helper that needs a `ColumnMapping` stays in `gates`.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/domain/tables/document`: runs the tests of this folder.
- **Tests:** `src/domain/tables/document/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
