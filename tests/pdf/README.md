---
description: "Test PDFs: synthetic PDFs that the tests load."
tags: [readme, tests]
timestamp: 2026-12-06T22:22:02Z
---

# Test PDFs

These PDFs hold synthetic data only. Git tracks them, and no script in this repo builds them again. Tests load them.

## Get started

```bash
uv run pytest -q src/adapters/readers/tests/test_pdf.py
```

## Files

| File | Holds |
|---|---|
| `digital.pdf` | One page, text layer, an income statement |
| `scanned.pdf` | `digital.pdf` rendered at 150 dpi as an image-only PDF |
| `statement.pdf` | Swedish account statement in real columns (`GOOD_MD` rows) |
| `statement_wrong.pdf` | Same layout, one printed amount wrong (`WRONG_MD`) |
| `statement_dag.pdf` | Same rows, custom column headers (`Dag`, `Vad`, `Kronor`) |
| `blank_3pages.pdf` | Three 200x200 pages, for the page-ceiling test |
| `blank_wide.pdf` | One 1500x700 page, for the render-cap test |

- **Built at run time:** `scan_pdf()` in `tests/test_use_case.py` builds only the blank scan.
