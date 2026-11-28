"""SpreadsheetML 2003 (Excel "XML Spreadsheet", often saved as ``.xls``) → grids of strings. defusedxml only."""

from __future__ import annotations

from adapters.readers.sheets import MAX_COLS, MAX_ROWS, cell_text
from domain.errors import UnsupportedFile

NAMESPACE = b"urn:schemas-microsoft-com:office:spreadsheet"
_NS = "{urn:schemas-microsoft-com:office:spreadsheet}"


def sniff(head: bytes) -> bool:
    """``head`` is lower-case (``camt053.sniff_head``): a Workbook root in the Excel 2003 namespace."""
    return b"<workbook" in head and NAMESPACE in head


def read_spreadsheetml(data: bytes) -> list[tuple[str, list[list[str]]]]:
    from defusedxml import ElementTree as SafeET
    from defusedxml.common import DefusedXmlException

    try:
        root = SafeET.fromstring(data)
    except (SafeET.ParseError, DefusedXmlException) as exc:
        raise UnsupportedFile(f"unreadable SpreadsheetML ({type(exc).__name__})") from exc
    out: list[tuple[str, list[list[str]]]] = []
    for i, ws in enumerate(root.iter(f"{_NS}Worksheet"), start=1):
        name = ws.get(f"{_NS}Name") or f"Sheet{i}"
        grid: list[list[str]] = []
        for row in ws.iter(f"{_NS}Row"):
            if len(grid) >= MAX_ROWS:
                break
            index = row.get(f"{_NS}Index")
            while index and len(grid) < min(int(index) - 1, MAX_ROWS):
                grid.append([])
            cells: list[str] = []
            for cell in row.findall(f"{_NS}Cell"):
                col = cell.get(f"{_NS}Index")
                while col and len(cells) < min(int(col) - 1, MAX_COLS):
                    cells.append("")
                data_el = cell.find(f"{_NS}Data")
                text = "".join(data_el.itertext()) if data_el is not None else ""
                cells.append(cell_text(text))
            grid.append(cells[:MAX_COLS])
        while grid and not any(grid[-1]):
            grid.pop()
        out.append((name, grid))
    return out
