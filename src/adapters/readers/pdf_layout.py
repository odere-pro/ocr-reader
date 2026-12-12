"""Deterministic table extraction from a digital PDF's text layer, using word positions (no model).

Lines are rebuilt from word y-positions; cells from horizontal gaps; columns from the header row found by the
standard aliases. Cells are assigned to the header column they overlap most, which handles right-aligned amounts.

A column gap is wider than a space or a thousands separator and narrower than a column gap. An amount can
continue after a space, as in ``-21 304,16``. The body is the following lines until a vertical gap much larger
than the usual line spacing (footer, notes). Free-text lines after the last transaction are footer or info
text, not table rows. The layout keeps closing-balance lines. Rotated text (watermarks, stamps) would
interleave with the table lines, so only upright characters stay.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from statistics import median
from typing import Any

from domain.document import SourceTable
from domain.mapping import ALIASES, FIELDS, alias_mapping, norm_header

KNOWN_HEADERS = {norm_header(a) for f in FIELDS for a in ALIASES[f]}
_CURRENCY_SUFFIX = re.compile(r"(sek|eur|usd|nok|dkk|gbp|chf|pln|kr)$")


def _known(text: str) -> bool:
    """A standard header name, also with a currency suffix: "Saldo (SEK)", "Amount EUR"."""
    n = norm_header(text)
    return n in KNOWN_HEADERS or _CURRENCY_SUFFIX.sub("", n) in KNOWN_HEADERS


Y_TOLERANCE = 2.5
_AMOUNT_RE = re.compile(r"^[(+\-−]?\s*\d{1,3}(?:[ .,']?\d{3})*(?:[.,]\d{1,2})?\)?-?$")
_DATE_RE = re.compile(r"\d{1,4}[-./]\d{1,2}[-./]\d{1,4}")
_GROUP_RE = re.compile(r"^\d{3}(?:[.,]\d{1,2})?\)?-?$")


@dataclass
class Cell:
    text: str
    x0: float
    x1: float
    words: list[tuple[str, float, float]] | None = None


@dataclass
class Line:
    top: float
    cells: list[Cell]
    size: float


def _lines(words: list[dict[str, Any]]) -> list[Line]:
    rows: list[list[dict[str, Any]]] = []
    for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
        if rows and abs(rows[-1][0]["top"] - w["top"]) <= Y_TOLERANCE:
            rows[-1].append(w)
        else:
            rows.append([w])
    out = []
    for row in rows:
        row.sort(key=lambda w: w["x0"])
        size = median(w["bottom"] - w["top"] for w in row) or 8.0
        gap = max(4.0, size * 0.9)
        cells: list[Cell] = []
        for w in row:
            word = (w["text"], w["x0"], w["x1"])
            if cells and w["x0"] - cells[-1].x1 <= gap:
                prev = cells[-1]
                cells[-1] = Cell(f"{prev.text} {w['text']}", prev.x0, w["x1"], [*(prev.words or []), word])
            else:
                cells.append(Cell(w["text"], w["x0"], w["x1"], [word]))
        out.append(Line(top=row[0]["top"], cells=cells, size=size))
    return out


def _split_header(cells: list[Cell]) -> list[Cell]:
    """Header columns can sit closer than the cell gap ("Saldo  Meddelande"): split where both parts are known."""
    out: list[Cell] = []
    for cell in cells:
        words = cell.words or [(cell.text, cell.x0, cell.x1)]
        start = 0
        for k in range(1, len(words)):
            left = " ".join(w[0] for w in words[start:k])
            rest = " ".join(w[0] for w in words[k:])
            if _known(left) and (_known(rest) or _known(words[k][0])):
                out.append(Cell(left, words[start][1], words[k - 1][2], words[start:k]))
                start = k
        rest_words = words[start:]
        out.append(Cell(" ".join(w[0] for w in rest_words), rest_words[0][1], rest_words[-1][2], rest_words))
    return out


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def _columns(header: list[Cell], data: list[Line]) -> list[tuple[float, float]]:
    """Column extents: header cell widened by overlapping amount cells (right-aligned amounts stick out left).
    Only amounts widen a column, so long free-text lines can't swallow their neighbours."""
    spans = [[c.x0, c.x1] for c in header]
    for line in data:
        for cell in line.cells:
            if not _AMOUNT_RE.match(cell.text):
                continue
            best = max(range(len(header)), key=lambda i: _overlap(cell.x0, cell.x1, header[i].x0, header[i].x1))
            if _overlap(cell.x0, cell.x1, header[best].x0, header[best].x1) > 0:
                spans[best][0] = min(spans[best][0], cell.x0)
                spans[best][1] = max(spans[best][1], cell.x1)
    return [(a, b) for a, b in spans]


def _split_at_columns(cell: Cell, header: list[Cell]) -> list[Cell]:
    """Split a data cell where a header column starts between two of its words (tight column gaps)."""
    words = cell.words or [(cell.text, cell.x0, cell.x1)]
    if len(words) < 2:
        return [cell]
    starts = [h.x0 for h in header]
    out, start = [], 0
    for k in range(1, len(words)):
        prev_end, nxt = words[k - 1][2], words[k]
        column_starts_here = any(prev_end < x <= nxt[1] + 1.0 for x in starts)
        amount_continues = words[k - 1][0][-1:].isdigit() and _GROUP_RE.match(nxt[0])
        if column_starts_here and not amount_continues:
            part = words[start:k]
            out.append(Cell(" ".join(w[0] for w in part), part[0][1], part[-1][2], part))
            start = k
    part = words[start:]
    out.append(Cell(" ".join(w[0] for w in part), part[0][1], part[-1][2], part))
    return out


def _assign(cell: Cell, columns: list[tuple[float, float]]) -> int:
    overlaps = [_overlap(cell.x0, cell.x1, a, b) for a, b in columns]
    if max(overlaps) > 0:
        return overlaps.index(max(overlaps))
    centre = (cell.x0 + cell.x1) / 2
    return min(range(len(columns)), key=lambda i: abs(centre - (columns[i][0] + columns[i][1]) / 2))


def tables_from_words(words: list[dict[str, Any]], page: int) -> list[SourceTable]:
    lines = _lines(words)
    tables: list[SourceTable] = []
    i = 0
    while i < len(lines):
        header = _split_header(lines[i].cells)
        if len(header) < 3 or alias_mapping([c.text for c in header]) is None:
            i += 1
            continue
        body: list[Line] = []
        spacing = lines[i].size * 2.2
        prev_top = lines[i].top
        j = i + 1
        while j < len(lines):
            step = lines[j].top - prev_top
            if body:
                spacing = median([b.top - a.top for a, b in zip([lines[i], *body], body, strict=False)])
            if step > max(spacing * 2.5, lines[j].size * 3):
                break
            body.append(lines[j])
            prev_top = lines[j].top
            j += 1
        for line in body:
            line.cells = [part for c in line.cells for part in _split_at_columns(c, header)]
        last = max((n for n, ln in enumerate(body) if any(_DATE_RE.search(c.text) for c in ln.cells)), default=-1)
        body = body[: last + 1] + [ln for ln in body[last + 1 :] if any(_AMOUNT_RE.match(c.text) for c in ln.cells)]
        columns = _columns(header, body)
        rows = []
        for line in body:
            row = [""] * len(header)
            for cell in line.cells:
                k = _assign(cell, columns)
                row[k] = f"{row[k]} {cell.text}".strip()
            rows.append(row)
        tables.append(SourceTable(page=page, index=len(tables) + 1, header=[c.text for c in header], rows=rows))
        i = j
    return tables


def _horizontal(char: dict[str, Any]) -> bool:
    """Unrotated, unskewed glyph (pdfplumber's "upright" is also true for e.g. 30° watermarks)."""
    matrix = char.get("matrix") or (1, 0, 0, 1)
    return abs(matrix[1]) < 0.01 and abs(matrix[2]) < 0.01


def page_tables(plumber_page: Any, page: int) -> list[SourceTable]:
    upright = plumber_page.filter(lambda o: o.get("object_type") != "char" or _horizontal(o))
    words = upright.extract_words(x_tolerance=1.5, y_tolerance=2, keep_blank_chars=False)
    return tables_from_words(words, page)
