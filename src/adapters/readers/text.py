"""CSV / TXT → grid: encoding detection, delimiter detection, fixed-width fallback.

Latin text has few bytes at or above 0x80 (accented letters). CJK and Cyrillic multi-byte text has many. The
cp1251 decode covers Cyrillic exports and is undefined only at byte 0x98. The latin-1 decode never fails,
because every byte maps. Column gaps come from the data lines, which carry a date, because free-text preamble
lines would hide the gaps. A gap is never a leading or trailing margin. Left text that runs on stays together.
In the other case, the right text starts inside the valley.
"""

from __future__ import annotations

import csv
import io
import re
from collections import Counter

DELIMITERS = (";", ",", "\t", "|")
ALIGN_SHARE = 0.8
_DATE_RE = re.compile(r"\d{1,4}[-./]\d{1,2}[-./]\d{1,4}")


def _decode_bom(data: bytes) -> tuple[str, str] | None:
    for bom, enc in ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16")):
        if data.startswith(bom):
            try:
                return data.decode(enc), enc
            except UnicodeDecodeError:
                return data[len(bom) :].decode("cp1252", errors="replace"), "cp1252"
    return None


def _cp1252(data: bytes) -> str | None:
    """cp1252 text, or None when it does not decode or holds C1 control characters (the wrong code page)."""
    try:
        text = data.decode("cp1252")
    except UnicodeDecodeError:
        return None
    return None if any("\x80" <= ch <= "\x9f" for ch in text) else text


def decode(data: bytes) -> tuple[str, str]:
    found = _decode_bom(data)
    if found is not None:
        return found
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    high = sum(b >= 0x80 for b in data) / len(data)
    if high < 0.3:
        if (text := _cp1252(data)) is not None:
            return text, "cp1252"
    else:
        try:
            return data.decode("cp1251"), "cp1251"
        except UnicodeDecodeError:
            pass
    return data.decode("latin-1"), "latin-1"


def _field_counts(lines: list[str], delimiter: str) -> Counter[int]:
    counts: Counter[int] = Counter()
    for row in csv.reader(lines, delimiter=delimiter):
        if any(c.strip() for c in row):
            counts[len(row)] += 1
    return counts


def _is_decimal_comma(lines: list[str]) -> bool:
    """Most unquoted commas sit between digits as '…9,99': they are decimal marks, not separators."""
    unquoted = [re.sub(r'"[^"]*"', "", ln) for ln in lines]
    total = sum(ln.count(",") for ln in unquoted)
    decimal = sum(len(re.findall(r"\d,\d{2}(?!\d)", ln)) for ln in unquoted)
    return total > 0 and decimal / total >= 0.5


def detect_delimiter(text: str) -> str | None:
    """The delimiter whose most common field count (≥ 2) covers the most lines."""
    lines = [ln for ln in text.splitlines()[:200] if ln.strip()]
    best: tuple[int, str] | None = None
    for d in DELIMITERS:
        if d == "," and _is_decimal_comma(lines):
            continue
        counts = _field_counts(lines, d)
        width, n = max(counts.items(), key=lambda kv: (kv[1], kv[0]), default=(1, 0))
        if width >= 2 and (best is None or n > best[0]):
            best = (n, d)
    return best[1] if best else None


def read_delimited(text: str, delimiter: str) -> list[list[str]]:
    return [[c.strip() for c in row] for row in csv.reader(io.StringIO(text), delimiter=delimiter)]


def read_fixed_width(text: str) -> list[list[str]]:
    """Columns = runs of ≥ 2 spaces that are blank on ≥ 80 % of the dated lines (single spaces never split)."""
    lines = [ln.rstrip() for ln in text.expandtabs(8).splitlines()]
    body = [ln for ln in lines if ln.strip()]
    if not body:
        return []
    data_lines = [ln for ln in body if _DATE_RE.search(ln)]
    if len(data_lines) >= 3:
        body = data_lines
    width = max(len(ln) for ln in body)
    padded = [ln.ljust(width) for ln in body]
    need = ALIGN_SHARE * len(padded)
    blank = [sum(ln[i] == " " for ln in padded) >= need for i in range(width)]
    cuts, i = [], 0
    while i < width:
        if blank[i]:
            j = i
            while j < width and blank[j]:
                j += 1
            if j - i >= 2 and i > 0 and j < width:
                cuts.append((i, j))
            i = j
        else:
            i += 1
    bounds, start = [], 0
    for a, b in cuts:
        bounds.append((start, a))
        start = b
    bounds.append((start, width))
    full = max(width, max(len(ln) for ln in lines))
    return [_split_line(ln.ljust(full), cuts) for ln in lines if ln.strip()]


def _split_line(line: str, cuts: list[tuple[int, int]]) -> list[str]:
    """Cut one line at the shared valleys; a minority line whose text overruns a valley keeps that text whole
    (text running on from the left cell stays in it, text starting inside the valley moves to the right cell)."""
    cells, start = [], 0
    for a, b in cuts:
        left_end, right_start = a, b
        if line[a:b].strip():
            if a > 0 and line[a - 1] != " " and not line.startswith("  ", a):
                end = a
                while end < len(line) and not line.startswith("  ", end):
                    end += 1
                left_end = end
                right_start = min(b, len(line) - len(line[end:].lstrip())) if end < b else end
            else:
                right_start = a + len(line[a:b]) - len(line[a:b].lstrip())
        cells.append(line[start:left_end].strip())
        start = max(right_start, left_end)
    cells.append(line[start:].strip())
    return cells
