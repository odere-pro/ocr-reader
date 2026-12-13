from __future__ import annotations

import itertools
import re
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from domain.document import SourceTable
from domain.mapping import RawRow
from domain.mapping.layout import looks_like_data
from domain.report import Gate

if TYPE_CHECKING:
    from domain.normalise.normalise import Normalised

ROWS_LEFT_OUT = "rows_left_out"
MAX_LISTED = 5
_TOTAL_RE = re.compile(r"(?i)\b(sub-?totals?|total(t|s|e|es|er|sumn?e?)?|(del)?summa|(del)?sum|"
                       r"(zwischen|gesamt)?summe|gesamt|yhteensä|i alt)\b")  # fmt: skip


@dataclass(frozen=True)
class UndatedRow:
    where: str
    amount: Decimal
    has_text: bool
    has_balance: bool
    is_pending: bool = False


@dataclass(frozen=True)
class PendingRow:
    page: int
    at: int
    amount: Decimal
    balance: Decimal | None


@dataclass(frozen=True)
class UnmappedTable:
    where: str
    same_width: bool


def undated_row(r: RawRow, amount: Decimal | None, *, is_pending: bool = False) -> UndatedRow | None:
    if not amount or any(ch.isalpha() for ch in r.values.get("booking_date", "")) or _TOTAL_RE.search(r.text):
        return None
    text = any(ch.isalpha() for ch in r.text)
    return UndatedRow(f"page {r.page} row {r.row}", amount, text, bool(r.values.get("balance")), is_pending)


def unmapped_table(t: SourceTable, columns: int) -> UnmappedTable | None:
    if not any(looks_like_data(row) for row in [t.header, *t.rows]):
        return None
    return UnmappedTable(f"page {t.page} table {t.index}", len(t.header) == columns)


def _listed(places: list[str], what: str) -> list[str]:
    return [f"{len(places)} {what}: {', '.join(places[:MAX_LISTED])}"] if places else []


def pending_proven(n: Normalised, model_pages: AbstractSet[int]) -> bool:
    newest, pending = n.transactions[-1], n.pending
    is_descending = n.info.source_order == "descending"
    end = 0 if is_descending else len(n.transactions)
    if any(p.at != end or p.page in model_pages for p in pending):
        return False
    oldest_first = pending[::-1] if is_descending else pending
    balances = [newest.balance, *(p.balance for p in oldest_first)]
    links = zip(itertools.pairwise(balances), oldest_first, strict=True)
    return all(a is not None and b == a + p.amount for (a, b), p in links)


def left_out_gates(
    n: Normalised, *, sum_proven: bool, chain_proven: bool, model_pages: AbstractSet[int] = frozenset()
) -> list[Gate]:
    if sum_proven or not n.transactions:
        return []
    total = sum((t.amount for t in n.transactions), Decimal(0))
    pending = chain_proven and pending_proven(n, model_pages)
    rows = [
        r.where
        for r in n.undated
        if not (pending and r.is_pending)
        and (r.has_text or abs(r.amount) != abs(total))
        and (r.has_balance or not chain_proven)
    ]
    tables = [t.where for t in n.unmapped if t.same_width or not chain_proven]
    problems = _listed(rows, "row(s) with an amount and no date")
    problems += _listed(tables, "table(s) with dated rows and unknown columns")
    return [Gate(name=ROWS_LEFT_OUT, passed=False, detail="; ".join(problems))] if problems else []
