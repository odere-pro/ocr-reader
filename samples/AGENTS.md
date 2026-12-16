---
description: "Agent rules of the synthetic samples: the generator, the seed and the scoring files."
tags: [agents, samples]
timestamp: 2026-12-06T22:22:04Z
---

# AGENTS.md: samples

Committed synthetic statements for manual scoring. Guide: [README.md](README.md). Policy: [ADR 0008](../docs/adr/0008-test-data-and-evidence.md).

## Layout

- **`csv/`:** `sample.csv` and `sample.standard.csv` (465 rows).
- **`bench/`:** 7 PDFs of 45 rows, with `truth.csv` and `truth.standard.csv`.
- **`statements/`:** 7 PDFs of 465 rows.
- **`formats/`:** 10 files in other formats, each with `<file>.truth.csv`.

## Rules

1. **Synthetic only:** never add a real statement, a real bank name or personal data. Change data in `generator.py` only.
2. **Truth for every sample:** a truth CSV beside it. `statements/` uses `csv/sample.standard.csv`.
3. **Proof:** `tests/test_samples_synthetic.py` must pass. Only that test parses `samples/`; the others read `tests/corpus`. `tests/test_synthetic_digests.py` checks the SHA-256 of each sample file: after a change, run `uv run python -m tests.synthetic_digests`.
4. **Keep it small:** add a sample only when `samples/` has no file of that format or layout.
5. **Mark the PDFs:** every PDF carries the `TESTDOKUMENT` footer.

## Commands

```bash
uv run ocr-reader parse samples/formats --expected-suffix .truth.csv
uv run ocr-reader parse samples/bench --expected samples/bench/truth.standard.csv
uv run ocr-reader parse samples/statements/landscape_panel.pdf --expected samples/csv/sample.standard.csv
uv run python .claude/skills/ocr-verify/scripts/qa_fixtures.py --dir samples/formats
```
