---
description: "Readers: sniff the bytes of a bank file and read each format into a table or page images, inside the input limits."
tags: [agents, readers]
timestamp: 2026-12-12T12:00:00Z
---

# readers

**Bottom line:** the readers. Code sniffs the bytes, picks one reader and reads the file into a table or page images. No reader calls a model.

## Why

A file name can be false, and a hostile file can be large or nested. The readers check the bytes and the limits before they parse ([ADR 0003](../../../docs/adr/0003-deterministic-first.md), [ADR 0004](../../../docs/adr/0004-local-only-security.md)).

## How

| File | What it holds |
|---|---|
| `__init__.py` | Re-exports `FileReader` and the names that other modules import |
| `registry.py` | `FileReader`: picks the reader by the sniffed file type, `MAX_PDF_PAGES` |
| `detect.py` | `sniff()`, `FILE_TYPES` and the ZIP limits |
| `text.py` | CSV and TXT: decode and find the delimiter |
| `sheets.py, spreadsheetml.py` | Excel, ODS and SpreadsheetML tables |
| `camt053.py, mt940.py, ofx.py` | The bank file formats |
| `bank_files.py` | `BankStatement`: the statements of one bank file |
| `pdf.py, pdf_layout.py` | PDF pages, page ranges and text-layer tables |
| `images.py` | Photo and scan pages: pixel cap, deskew, token budget |

- **One registry:** only `registry.py` calls a format reader to read a file. `detect.py` imports `camt053.py`, `mt940.py`, `ofx.py` and `spreadsheetml.py` only for their `sniff` functions. Put no logic in `__init__.py`.
- **Sniff bytes, not names:** `sniff()` decides the file type. Never trust an extension, for example an `.xls` that is an HTML table.
- **Archive limits:** `.xlsx` and `.ods` files are archives. Before you read one, reject it when it is over 100 MB unpacked (`MAX_UNZIPPED`). Also reject it at over 2000 entries or over a 100x ratio.
- **XML:** parse XML only after `defusedxml.defuse_stdlib()` (`wiring.py`, `cli/app.py`).
- **HTML:** drop hidden and non-content elements before reading a table.
- **Images:** set `Image.MAX_IMAGE_PIXELS = 40_000_000` and call `ImageOps.exif_transpose()` on photos.
- **PDF:** render a page only on demand. Never rasterise a digital PDF whose tables pass.
- **No model:** `camt053.py`, `mt940.py` and `ofx.py` import no model client (`drift.py` checks it).
- **Run:** `uv run pytest src/adapters/readers`: runs the tests of this folder.
- **Tests:** `src/adapters/readers/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
