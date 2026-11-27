"""Parse tables out of model output: Markdown pipe tables, HTML <table>, tab-separated blocks. Pure."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

_SEP_RE = re.compile(r"^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")
_CELL_SPLIT_RE = re.compile(r"(?<!\\)\|")
_BOLD_RE = re.compile(r"(\*\*|__)(.+?)\1")
_BR_RE = re.compile(r"<br\s*/?>", re.I)
_HTML_TABLE_RE = re.compile(r"<table\b.*?</table\s*>", re.S | re.I)


@dataclass
class Table:
    index: int  # 1-based within the page
    header: list[str]
    rows: list[list[str]]
    line: int  # 1-based line where the header sits
    caption: str | None = None
    ragged_rows: list[int] = field(default_factory=list)  # 1-based data rows whose cell count != header
    repairs: list[str] = field(default_factory=list)  # minor, deterministic repairs applied while parsing

    @property
    def width(self) -> int:
        return max([len(self.header), *(len(r) for r in self.rows)])


def _clean_cell(cell: str) -> str:
    cell = cell.strip().replace("\\|", "|")
    cell = _BR_RE.sub(" ", cell)
    cell = _BOLD_RE.sub(r"\2", cell)
    return " ".join(cell.split())


def split_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [_clean_cell(c) for c in _CELL_SPLIT_RE.split(s)]


def _is_separator(line: str) -> bool:
    return bool(_SEP_RE.match(line)) and "-" in line


def _caption(lines: list[str], header_idx: int) -> str | None:
    for j in range(header_idx - 1, max(-1, header_idx - 4), -1):
        text = lines[j].strip()
        if not text:
            continue
        if "|" in text:
            return None
        return text.lstrip("#").strip() or None
    return None


MAX_COLSPAN = 64
MAX_ROWSPAN = 64
_SKIP_TAGS = frozenset({"script", "style", "template", "noscript", "svg", "head"})
_VOID_TAGS = frozenset(
    {"br", "img", "hr", "input", "meta", "link", "col", "wbr", "area", "base", "source", "track", "embed"}
)
_DISPLAY_NONE_RE = re.compile(r"display\s*:\s*none", re.I)


def _bounded_span(value: str | None, cap: int) -> int:
    return min(int(value), cap) if value and value.isdigit() and int(value) > 0 else 1


def _is_hidden(attrs: list[tuple[str, str | None]]) -> bool:
    for name, value in attrs:
        if name == "hidden":
            return True
        if name == "style" and value and _DISPLAY_NONE_RE.search(value):
            return True
    return False


class _HtmlTableParser(HTMLParser):
    """Collect rows of cell text from one <table>; colspan cells are padded with empty cells and
    rowspan cells are replicated into the rows below (both capped).

    Script/style/template/noscript/svg/head, comments and hidden elements are dropped.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_tag: str | None = None
        self._skip_depth = 0
        self.rows: list[list[str]] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None
        self._span = 1
        self._rowspan = 1
        self._pending: dict[int, list] = {}  # column -> [text, rows still to fill]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skip_tag is not None:
            if tag == self._skip_tag:
                self._skip_depth += 1
            return
        if tag not in _VOID_TAGS and (tag in _SKIP_TAGS or _is_hidden(attrs)):
            self._skip_tag, self._skip_depth = tag, 1
            return
        if _is_hidden(attrs):
            return
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th"):
            if self._row is None:
                self._row = []
            self._cell = []
            span = dict(attrs).get("colspan") or "1"
            self._span = _bounded_span(span, MAX_COLSPAN)
            self._rowspan = _bounded_span(dict(attrs).get("rowspan"), MAX_ROWSPAN)
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if self._skip_tag is not None:
            if tag == self._skip_tag:
                self._skip_depth -= 1
                if self._skip_depth == 0:
                    self._skip_tag = None
            return
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._fill_pending(self._row)
            text = _clean_cell("".join(self._cell))
            if self._rowspan > 1:
                for k in range(self._span):
                    self._pending[len(self._row) + k] = ["" if k else text, self._rowspan - 1]
            self._row.append(text)
            self._row.extend([""] * (self._span - 1))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self._fill_pending(self._row)
            if any(c for c in self._row) or self._row:
                self.rows.append(self._row)
            self._row = None

    def _fill_pending(self, row: list[str]) -> None:
        """Insert rowspan cells from earlier rows that sit at the current column."""
        while (slot := self._pending.get(len(row))) is not None:
            row.append(slot[0])
            slot[1] -= 1
            if slot[1] <= 0:
                del self._pending[len(row) - 1]

    def handle_data(self, data: str) -> None:
        if self._skip_tag is None and self._cell is not None:
            self._cell.append(data)


class _HiddenSpanFinder(HTMLParser):
    """Find character spans of comments and skipped/hidden elements in a whole document."""

    def __init__(self, text: str) -> None:
        super().__init__(convert_charrefs=True)
        self._text = text
        self._line_starts = [0]
        for ln in text.splitlines(keepends=True):
            self._line_starts.append(self._line_starts[-1] + len(ln))
        self.spans: list[tuple[int, int]] = []
        self._skip_tag: str | None = None
        self._skip_depth = 0
        self._skip_start = 0

    def _offset(self) -> int:
        line, col = self.getpos()
        return self._line_starts[min(line - 1, len(self._line_starts) - 1)] + col

    def handle_comment(self, data: str) -> None:
        if self._skip_tag is not None:
            return
        start = self._offset()
        end = self._text.find("-->", start)
        self.spans.append((start, len(self._text) if end < 0 else end + 3))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skip_tag is not None:
            if tag == self._skip_tag:
                self._skip_depth += 1
        elif tag not in _VOID_TAGS and (tag in _SKIP_TAGS or _is_hidden(attrs)):
            self._skip_tag, self._skip_depth, self._skip_start = tag, 1, self._offset()

    def handle_endtag(self, tag: str) -> None:
        if self._skip_tag is None or tag != self._skip_tag:
            return
        self._skip_depth -= 1
        if self._skip_depth == 0:
            start = self._offset()
            end = self._text.find(">", start)
            self.spans.append((self._skip_start, len(self._text) if end < 0 else end + 1))
            self._skip_tag = None

    def finish(self) -> None:
        self.close()
        if self._skip_tag is not None:  # never closed: hidden to the end of the document
            self.spans.append((self._skip_start, len(self._text)))
            self._skip_tag = None


def _strip_hidden(markdown: str) -> str:
    """Blank comments and script/style/template/noscript/svg/head/hidden elements (newlines kept)."""
    if "<" not in markdown:
        return markdown
    finder = _HiddenSpanFinder(markdown)
    finder.feed(markdown)
    finder.finish()
    if not finder.spans:
        return markdown
    out: list[str] = []
    pos = 0
    for start, end in sorted(finder.spans):
        if start < pos:
            continue
        out.append(markdown[pos:start])
        out.append("\n" * markdown.count("\n", start, end))
        pos = end
    out.append(markdown[pos:])
    return "".join(out)


def _html_tables(markdown: str) -> tuple[str, list[Table]]:
    """Parse <table> blocks; return the markdown with them blanked out (line numbers kept) and the tables."""
    tables: list[Table] = []
    markdown = _strip_hidden(markdown)
    lines_before = markdown.splitlines()

    def blank(match: re.Match[str]) -> str:
        parser = _HtmlTableParser()
        parser.feed(match.group(0))
        rows = [r for r in parser.rows if r]
        if rows:
            line = markdown.count("\n", 0, match.start())
            header, data = rows[0], rows[1:]
            ragged = [i for i, r in enumerate(data, start=1) if len(r) != len(header)]
            tables.append(Table(0, header, data, line + 1, _caption(lines_before, line), ragged))
        return "\n" * match.group(0).count("\n")

    return _HTML_TABLE_RE.sub(blank, markdown), tables


def _tab_tables(markdown: str) -> tuple[str, list[Table]]:
    """Blocks of tab-separated lines (some models ignore the pipe-table instruction). First line = header."""
    lines = markdown.splitlines()
    tables: list[Table] = []
    i = 0
    while i < len(lines):
        if lines[i].count("\t") >= 1 and "|" not in lines[i]:
            j = i
            while j < len(lines) and lines[j].count("\t") >= 1 and "|" not in lines[j]:
                j += 1
            if j - i >= 3:  # header + at least two rows
                header = [_clean_cell(c) for c in lines[i].split("\t")]
                rows = [[_clean_cell(c) for c in ln.split("\t")] for ln in lines[i + 1 : j]]
                ragged = [k for k, r in enumerate(rows, start=1) if len(r) != len(header)]
                tables.append(Table(0, header, rows, i + 1, _caption(lines, i), ragged))
                for k in range(i, j):
                    lines[k] = ""
            i = j
        else:
            i += 1
    return "\n".join(lines), tables


def find_tables(markdown: str) -> list[Table]:
    markdown, html = _html_tables(markdown)
    markdown, tabbed = _tab_tables(markdown)
    tables = sorted(_pipe_tables(markdown) + html + tabbed, key=lambda t: t.line)
    for i, t in enumerate(tables, start=1):
        t.index = i
    return tables


_DESC_HEADER_RE = re.compile(
    r"descr|text|details?|narrative|particulars|memo|payee|merchant|beskrivning|verwendung|buchungstext|libell",
    re.I,
)
_TYPED_CELL_RE = re.compile(r"^[\d\s.,:/+\-\u2212()]*\d[\d\s.,:/+\-\u2212()]*(?:\s?[A-Za-z]{1,3})?$")


def _typed_or_empty(cell: str) -> bool:
    return not cell or bool(_TYPED_CELL_RE.match(cell))


def _repair_unescaped_pipes(header: list[str], cells: list[str]) -> list[str] | None:
    """Rejoin excess middle cells into the single description column; None if the shape does not fit."""
    desc = [i for i, h in enumerate(header) if _DESC_HEADER_RE.search(h)]
    if len(desc) != 1 or len(cells) <= len(header):
        return None
    d = desc[0]
    tail = len(header) - d - 1
    if d == 0 and tail == 0:
        return None
    head_cells = cells[:d]
    tail_cells = cells[len(cells) - tail :] if tail else []
    if not all(_typed_or_empty(c) for c in head_cells + tail_cells):
        return None
    middle = cells[d : len(cells) - tail]
    return [*head_cells, " | ".join(c for c in middle if c), *tail_cells]


def _pipe_tables(markdown: str) -> list[Table]:
    lines = markdown.splitlines()
    tables: list[Table] = []
    i = 0
    while i < len(lines) - 1:
        if "|" in lines[i] and _is_separator(lines[i + 1]) and ("|" in lines[i + 1] or lines[i].count("|") >= 2):
            header = split_row(lines[i])
            rows: list[list[str]] = []
            ragged: list[int] = []
            repairs: list[str] = []
            j = i + 2
            while j < len(lines) and lines[j].strip() and "|" in lines[j]:
                cells = split_row(lines[j])
                fixed = _repair_unescaped_pipes(header, cells)
                if fixed is not None:
                    extra = len(cells) - len(header) + 1
                    repairs.append(f"row {len(rows) + 1}: rejoined {extra} cells split by unescaped '|'")
                    cells = fixed
                if len(cells) != len(header):
                    ragged.append(len(rows) + 1)
                rows.append(cells)
                j += 1
            tables.append(
                Table(
                    index=len(tables) + 1,
                    header=header,
                    rows=rows,
                    line=i + 1,
                    caption=_caption(lines, i),
                    ragged_rows=ragged,
                    repairs=repairs,
                )
            )
            i = j
        else:
            i += 1
    return tables
