---
description: "Synthetic samples: the statements that the generator makes from a fixed seed."
tags: [readme, samples]
timestamp: 2026-12-06T22:22:04Z
---

# Synthetic Samples

All data is synthetic: `generator.py` invents every transaction from a fixed seed. Bank names are fictional (`TESTDOKUMENT`). Real statements are never committed.

## Score Against Ground Truth

```bash
uv run ocr-reader parse samples/formats --expected-suffix .truth.csv
uv run ocr-reader parse samples/bench --expected samples/bench/truth.standard.csv
uv run ocr-reader parse samples/statements/landscape_panel.pdf --expected samples/csv/sample.standard.csv
```

- **Output:** each file gets status, bank, rows, method, model calls, straight-through, accuracy, seconds and job.
- **Dashboard:** every run is recorded in `ocr-reader.db` in `out/`. See [CLI guide](../docs/cli.md).
- **Model:** scans and photos need the local model `qwen3.5:latest`. Digital PDFs with a known layout do not. See [models](../docs/models.md).

## Folders & Files

`samples/` is committed. `.gitignore` re-includes it with `!samples/**`. One test reads it: the proof below.

| Path | Purpose |
|---|---|
| `csv/sample.csv` | 465 transactions in the Handelsbanken export layout. Columns `Reskontradatum;Transaktionsdatum;Text;Belopp;Saldo;Meddelande`, `;` separated, decimal comma. |
| `csv/sample.standard.csv` | The same 465 rows in the standard schema. Ground truth for `parse --expected`. |
| `bench/` | 7 PDFs (5 digital layouts, 2 scans) with 45 rows each. Keys: `truth.csv`, `truth.standard.csv` (45 rows each). |
| `statements/` | 7 full PDFs (5 digital, 2 scans) of all 465 rows. For stress tests. |
| `formats/` | 10 files in other formats, each with `<file>.truth.csv`. Nine share a name with `tests/corpus/`, not the content. See below. |
| `tests/corpus/` | Test corpus: 62 files (31 data files, 30 `.truth.csv`, `MANIFEST.json`), all tracked. See [ADR 0008](../docs/adr/0008-test-data-and-evidence.md). |

### formats/

- **Text:** `hb_export.csv`, `nordbank_latin1.csv`, `eurobank_debit_credit.csv`, `usbank_mdy.csv`, `direction_tab.txt`, `fixed_width.txt`.
- **Spreadsheets:** `statement.xlsx`, `statement.ods`, `html_export.xls` (HTML table).
- **Photo:** `photo_page1.jpg`.
- **Truth rows:** 9 files have 45 rows. The photo key has 20 rows.

### tests/corpus/ and QA

- **Corpus:** synthetic files made with seed `20260301`. `.claude/skills/ocr-verify/scripts/qa_fixtures.py` reads `tests/corpus` by default.
- **Skipped:** the script skips every `.pdf` and image file, because scans and photos need the model. See [test policy](../docs/adr/0008-test-data-and-evidence.md).
- **Extra run:** `make test qa` runs `doctor`, so it needs the model server. It also runs `.claude/skills/ocr-verify/scripts/qa_fixtures.py --dir samples/formats` when that folder exists.
- **Flags:** `--dir`, `--baseline FILE`, `--write FILE`, `--concurrent N`.

```bash
uv run python .claude/skills/ocr-verify/scripts/qa_fixtures.py --dir tests/corpus
uv run python .claude/skills/ocr-verify/scripts/qa_fixtures.py --dir samples/formats
```

## Generators

```bash
uv run python samples/generator.py --check            # each text file is what the generator writes
uv run pytest -q tests/test_samples_synthetic.py      # the proof for every file
```

- **Text files:** `generator.py` writes them, the same bytes each time. It reads nothing.
- **Spreadsheets and digital PDFs:** the test reads each one. It must hold exactly the generated rows.
- **Scans and the photo:** the test draws the digital twin again as a picture. No block of 8 by 8 pixels may differ by 20 grey levels.
- **Not in the tree:** the program that drew the PDFs, spreadsheets and photo. Keep those files. See [ADR 0008](../docs/adr/0008-test-data-and-evidence.md).

## PDF Layouts

Every PDF carries a `TESTDOKUMENT` footer. Branded layouts add a faint diagonal watermark. Bank names are altered, for example "Handelbank Nord". There are no real logos.

| File | Pages | What it tests |
|---|---:|---|
| `classic.pdf` | 11 | Portrait, plain header, zebra rows, oldest first. The baseline. |
| `landscape_panel.pdf` | 19 | Landscape. Branded bar, holder panel, balance box, grid table, info text. The table fills part of the page. |
| `landscape_panel_scan.pdf` | 19 | Same, image only (tilted, speckled). |
| `branded_portrait.pdf` | 12 | Portrait. Branded header with summary box, newest first, plain rules, info text. |
| `sections.pdf` | 11 | Serif font, month sections with `Summa <månad>` subtotals, other header names (`Bokföringsdag`, `Valutadag`, `Beskrivning`, `Belopp (SEK)`, `Saldo (SEK)`), short dates `26-11-27`, newest first. |
| `sections_scan.pdf` | 11 | Same, image only. |
| `compact_landscape.pdf` | 18 | Landscape monospace. Column order changed (`Transaktionsdatum` first), extra `Verifikationsnr` column, no thousands separator. |

- **Balance lines:** every layout has opening and closing balance lines. The extractor skips them and the subtotals because they have no date.
- **Page counts:** they are for the 465-row PDFs in `statements/`. The `bench/` copies are shorter.

## Another Tool

To check the extractor is not tuned to these layouts, print the CSV with other software.

- **LibreOffice:** open `csv/sample.csv` in Calc with separator `;`. Repeat the header row on each page. Export as PDF.
- **Excel or Numbers:** open `csv/sample.csv` with separator `;`. Set print titles to the header row. Export as PDF.
