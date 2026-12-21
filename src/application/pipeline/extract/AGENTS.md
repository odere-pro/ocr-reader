---
description: "Extract: read the pages of a file, and re-read a flagged page once."
tags: [agents, extract]
timestamp: 2026-12-13T12:00:00Z
---

# extract

**Bottom line:** the extract stage. It reads each page and re-reads a flagged page once.

## Why

A scan can read badly. One re-read can fix it, and code keeps the better reading.

## How

| File | What it holds |
|---|---|
| `stage_extract.py` | The extract stage |
| `zoom_read.py` | The zoomed re-read |
| `stage_host.py` | `StageHost`: the shared base of the stages |

- **One repair re-read:** re-read a flagged page once, a scanned page at `retry_dpi`. Keep the retry only if its problems drop.
- **Image repair for text pages:** a repair re-read of a text-layer page reads the image, not the text layer.
- **Cross-read:** the zoomed bands and an unkept retry only check the page reading. A text cell that differs keeps the page value. A value date takes the strict majority, and a tie keeps the page value. Amounts and the booking date match the rows, so no vote changes them. Each difference makes `ocr_cross_read` send the page to review. No extra reading breaks a tie, because the zoomed and native readings changed made-up names to known brands more often than the page reading did.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/application/pipeline/extract`: runs the tests of this folder.
- **Tests:** `src/application/pipeline/extract/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
