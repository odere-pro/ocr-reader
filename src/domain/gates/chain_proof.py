from __future__ import annotations

import itertools
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import NamedTuple

from domain.document import DocPage
from domain.document.table_checks import Cell, has_unknown_number, number_digits, text_numbers
from domain.gates.gates import chain_verified, count_transaction_lines
from domain.mapping import RawRow
from domain.normalise import _CLOSING_RE, _OPENING_RE, Normalised
from domain.recipe import Recipe, RecipeRun, to_mapping

MONEY = ("amount", "debit", "credit", "balance")
DATES = ("booking_date", "value_date")
CODE_READ = frozenset({"text", "sheet"})

RowKey = tuple[int | None, int | None]
Doubt = tuple[int, str]


class _Line(NamedTuple):
    own: str
    block: str


class _Number(NamedTuple):
    digits: str
    negative: bool
    loose: bool


_MONEY_RE = re.compile(
    r"(?<![\w.,+(−–—-])(?P<lead>[+(−–—-]?)(?P<whole>\d{1,3}(?:[   .,'’]\d{3})+|\d+)[.,]\d{2}(?!\d)"  # noqa: RUF001  intentional: Unicode minus/dash/space variants are parsed on purpose
    r"(?P<tail>[−–—-](?!\w)|\))?(?:\s?(?P<mark>CR|DR|D|C|KREDIT|DEBET)\b)?",  # noqa: RUF001  intentional: Unicode minus/dash/space variants are parsed on purpose
    re.IGNORECASE,
)
_MINUS = frozenset("−–—-")  # noqa: RUF001  intentional: Unicode minus/dash/space variants are parsed on purpose
_LONE_SIGN = re.compile(r"^\s*(?:[+−–—-](?:\s|$)|\))|(?:^|\s)[+(−–—-]\s*$")  # noqa: RUF001  intentional: Unicode minus/dash/space variants are parsed on purpose


def _number(m: re.Match[str]) -> _Number | None:
    lead, tail, mark = m["lead"], m["tail"] or "", (m["mark"] or "").upper()
    if (lead == "(") != (tail == ")"):
        return None
    negative = lead == "(" or any(s in _MINUS for s in (*lead, *tail)) or mark in {"DR", "D", "DEBET"}
    digits = number_digits(m.group()).lstrip("0")
    return _Number(digits, negative and bool(digits), not lead and any(ch.isspace() for ch in m["whole"]))


def _numbers(text: str) -> list[_Number] | None:
    out: list[_Number] = []
    end = 0
    for m in _MONEY_RE.finditer(text):
        number = _number(m)
        if number is None or _LONE_SIGN.search(text[end : m.start()]):
            return None
        out.append(number)
        end = m.end()
    return None if out and _LONE_SIGN.search(text[end:]) else out


def _lines(text: str) -> list[_Line]:
    out: list[_Line] = []
    for line in text.splitlines():
        if count_transaction_lines(line):
            out.append(_Line(line, line))
        elif out:
            out[-1] = out[-1]._replace(block=f"{out[-1].block}\n{line}")
    return out


def _without_dates(raw: RawRow, line: str) -> str | None:
    pos = 0
    for f, value in raw.values.items():
        if f not in DATES or not value:
            continue
        m = re.compile(rf"(?<!\d){re.escape(value)}(?!\d)").search(line, pos)
        if m is None:
            return None
        pos = m.end()
        line = line[: m.start()] + " " * len(m.group()) + line[pos:]
    return line


def _anchored(raw: RawRow, targets: Sequence[str]) -> set[str]:
    out: set[str] = set()
    after_money = False
    for f in targets:
        if f not in MONEY:
            after_money = False
        elif raw.values.get(f):
            if after_money:
                out.add(f)
            after_money = True
    return out


def _unprinted(raw: RawRow, line: _Line, targets: Sequence[str]) -> set[str]:
    cells = [(f, number) for f in raw.values if f not in DATES for number in _numbers(raw.values[f]) or [None]]
    cells = [(f, number) for f, number in cells if number is not None or (f in MONEY and raw.values[f])]
    printed = _numbers(_without_dates(raw, line.own) or "")
    money = {f for f, _ in cells if f in MONEY}
    if printed is None or len(printed) != len(cells):
        return money
    anchored = _anchored(raw, targets)
    differ = {
        f
        for (f, number), p in zip(cells, printed, strict=True)
        if number is None or number[:2] != p[:2] or (p.loose and f not in anchored)
    }
    return differ if differ <= money else money


def _others_printed(raw: RawRow, line: _Line) -> bool:
    if _without_dates(raw, line.own) is None:
        return False
    known = text_numbers(line.block)
    others = [v for f, v in raw.values.items() if f not in MONEY]
    return not any(has_unknown_number(v, known) for v in [*others, *raw.extra.values()])


def _page_lines(n: Normalised, raws: Mapping[RowKey, RawRow], page: int, text: str) -> dict[RowKey, _Line]:
    keys = sorted((page, t.source_row or 0) for t in n.transactions if t.source_page == page)
    lines = _lines(text)
    if len(keys) != len(lines) or any(k not in raws for k in keys):
        return {}
    pairs: dict[RowKey, _Line] = dict(zip(keys, lines, strict=True))
    return pairs if all(_others_printed(raws[k], line) for k, line in pairs.items()) else {}


def _doubts(
    n: Normalised,
    raws: Mapping[RowKey, RawRow],
    targets: Sequence[str],
    pages: list[DocPage],
    texts: Mapping[int, str],
) -> list[set[Doubt]]:
    by_code = {p.number for p in pages if p.method in CODE_READ}
    lines: dict[RowKey, _Line] = {}
    for page in {t.source_page or 0 for t in n.transactions} - by_code:
        lines |= _page_lines(n, raws, page, texts.get(page, ""))
    out: list[set[Doubt]] = []
    for i, t in enumerate(n.transactions):
        key = (t.source_page, t.source_row)
        if t.source_page in by_code:
            out.append(set())
        elif key not in lines:
            out.append({(i, f) for f in MONEY})
        else:
            out.append({(i, f) for f in _unprinted(raws[key], lines[key], targets)})
    return out


def _printed_apart(value: Decimal | None, label: re.Pattern[str], texts: Mapping[int, str], which: int) -> bool:
    if value is None:
        return False
    apart = [x for page in sorted(texts) for x in texts[page].splitlines() if not count_transaction_lines(x)]
    behind = [numbers[0] for x in apart if (m := label.search(x)) and (numbers := _numbers(x[m.end() :]))]
    digits = number_digits(f"{value:.2f}").lstrip("0")
    return bool(behind) and behind[which][:2] == (digits, value < 0)


def _order_known(n: Normalised, texts: Mapping[int, str]) -> bool:
    tx = n.transactions
    if any(a.booking_date > b.booking_date for a, b in itertools.pairwise(tx)):
        return False
    if tx[0].booking_date < tx[-1].booking_date:
        return True
    opens = tx[0].balance_verified is True and _printed_apart(n.printed_opening, _OPENING_RE, texts, 0)
    return opens or (tx[-1].balance == n.printed_closing and _printed_apart(n.printed_closing, _CLOSING_RE, texts, -1))


def _link_doubts(n: Normalised, doubts: list[set[Doubt]], i: int, texts: Mapping[int, str]) -> set[Doubt] | None:
    if n.transactions[i].balance_verified is not True:
        return None
    if i == 0:
        return doubts[0] if _printed_apart(n.printed_opening, _OPENING_RE, texts, 0) else None
    return doubts[i] | (doubts[i - 1] & {(i - 1, "balance")})


def _is_proven(n: Normalised, doubts: list[set[Doubt]], cell: Doubt, texts: Mapping[int, str]) -> bool:
    i, name = cell
    if _link_doubts(n, doubts, i, texts) != {cell}:
        return False
    if name != "balance":
        return True
    tx = n.transactions
    if i + 1 == len(tx):
        return tx[i].balance == n.printed_closing and _printed_apart(n.printed_closing, _CLOSING_RE, texts, -1)
    cancels = tx[i].amount + tx[i + 1].amount == 0
    return not cancels and _link_doubts(n, doubts, i + 1, texts) == {cell}


def proven_cells(
    run: RecipeRun, recipe: Recipe, pages: list[DocPage], texts: Mapping[int, str], page: int
) -> frozenset[Cell]:
    n = run.normalised
    doc = next((p for p in pages if p.number == page), None)
    mapped = [(t, m) for t in (doc.tables if doc else []) if (m := to_mapping(recipe, t.header)) is not None]
    if len(mapped) != 1:
        return frozenset()
    if not chain_verified(n) or not _order_known(n, texts):
        return frozenset()
    counts = Counter((r.page, r.row) for r in run.applied.rows)
    raws: dict[RowKey, RawRow] = {(r.page, r.row): r for r in run.applied.rows if counts[r.page, r.row] == 1}
    doubts = _doubts(n, raws, run.mapping.targets, pages, texts)
    on_page = [c for i, t in enumerate(n.transactions) if t.source_page == page for c in doubts[i]]
    if not all(_is_proven(n, doubts, c, texts) for c in on_page):
        return frozenset()
    table, mapping = mapped[0]
    offsets = {table.row_number(k): k for k in range(len(table.rows))}
    return frozenset(
        (table.index, offsets[n.transactions[i].source_row or 0], mapping.targets.index(name)) for i, name in on_page
    )
