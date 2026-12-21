from __future__ import annotations

import itertools
import re
from collections.abc import Mapping

from domain.tables.document.document import SourceTable
from domain.tables.document.markdown_tables import find_tables

TXN_DATE = re.compile(r"(?:\S*\d\S*\s+){0,2}?(?<!\d)\d{2,4}[-./]\d{1,2}[-./]\d{1,4}(?!\d)")
TXN_AMOUNT = re.compile(r"[-−]?\d[\d  .,']*[.,]\d{2}(?!\d)")  # noqa: RUF001


def band_key(page: int, band: int) -> str:
    return f"debug/band-{band}-{page:03d}.md"


def vote_key(page: int) -> str:
    return f"debug/vote-{page:03d}.md"


def band_readings(debug: Mapping[str, str], page: int) -> list[str]:
    keys = itertools.takewhile(lambda key: key in debug, (band_key(page, k) for k in range(9)))
    return [debug[key] for key in keys]


def band_tables(markdown: str, page: int) -> list[SourceTable]:
    out = []
    for t in find_tables(markdown):
        data = any(TXN_DATE.search(h) or TXN_AMOUNT.fullmatch(h.strip()) for h in t.header)
        out.append(SourceTable(page=page, index=t.index, header=t.header, rows=[t.header, *t.rows] if data else t.rows))
    return out
