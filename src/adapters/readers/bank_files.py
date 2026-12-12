# pii-scan: synthetic
"""What CAMT.053, OFX and MT940 share: amounts as printed, account ids, joining one account's statements.

``_NO_DATE`` looks like a date to the normaliser and never is one, so its row is a parse error. The statements
of one account are consecutive. When neither balance, or both, match and the dates do not tell, the opening
balance is a guess. A group lends its currency only to join, so the printed currency comes from the pages.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import replace
from decimal import Decimal
from typing import NamedTuple

from domain.account_split import account_groups
from domain.document import DocPage, SourceTable
from domain.ibans import iban_valid
from domain.statement_gates import OPENING_LABEL, accounts_named
from domain.values import CURRENCY_CODES, parse_amount

OPENING, CLOSING = OPENING_LABEL, "Closing balance"
_THREE_DECIMALS = re.compile(r"\.\d{3}$")
_BIC_RE = re.compile(r"[A-Z]{6}[A-Z0-9]{2}(?:[A-Z0-9]{3})?")
_UNREADABLE = "unreadable:"
_NO_DATE = "0000-00-00"
_MAX_SHOWN = 40


class BankStatement(NamedTuple):
    """One statement of a bank file: its grid (header row first) and whose it is (None: the file does not say)."""

    grid: list[list[str]]
    account: str | None
    currency: str | None
    warnings: tuple[str, ...] = ()
    pending: int = 0
    number: str | None = None
    is_unclear: bool = False
    bic: str | None = None
    issuer: str | None = None


def unreadable(text: str) -> str:
    """A money cell that cannot be read, with its raw text: never a number to the normaliser, so a parse error."""
    return f"{_UNREADABLE} {text[:_MAX_SHOWN]}"


def is_unreadable(cell: str) -> bool:
    return cell.startswith(_UNREADABLE)


def unreadable_date(text: str) -> str:
    """The same for a date cell. An empty one would make the row a summary line, which is not counted."""
    return f"{_NO_DATE} {_UNREADABLE} {text[:_MAX_SHOWN]}"


def iban_currency(key: str) -> str | None:
    """The currency code written behind an IBAN ("SE45...SEK"): it is no part of the account."""
    code = key[-3:]
    return code if code in CURRENCY_CODES and iban_valid(key[:-3]) and not iban_valid(key) else None


def account_key(text: str) -> str | None:
    """An account id without spaces, upper case, so two spellings of one account compare equal; None for one without
    any letter or digit."""
    key = "".join(text.split()).upper()
    key = key.removesuffix(iban_currency(key) or "")
    return key if any(ch.isalnum() for ch in key) else None


def bic_code(text: str) -> str | None:
    """``text`` when it has the shape of a BIC."""
    code = "".join(text.split()).upper()
    return code if _BIC_RE.fullmatch(code) else None


def amount_text(text: str) -> str:
    """``text`` (decimal point) with exactly three decimals padded to four: "5.125" alone looks like thousands."""
    return f"{text}0" if _THREE_DECIMALS.search(text) else text


def money_text(value: Decimal) -> str:
    """At least two decimals, and every further digit that is not a trailing zero."""
    whole, _, decimals = f"{value:f}".partition(".")
    return amount_text(f"{whole}.{decimals.rstrip('0').ljust(2, '0')}")


def statement_page(number: int, statement: BankStatement) -> DocPage:
    """The page of one statement. Its header row is known, so no row is searched for it and none is dropped."""
    header, *rows = [[c.strip() for c in row] for row in statement.grid] or [[]]
    table = SourceTable(number, 1, header, rows, row_numbers=list(range(2, len(rows) + 2)))
    return DocPage(
        number=number,
        method="sheet",
        tables=[table] if rows else [],
        warnings=list(statement.warnings),
        account=statement.account,
        currency=statement.currency,
        pending=statement.pending,
        account_number=statement.number,
        is_unclear=statement.is_unclear,
        bic=statement.bic,
        issuer=statement.issuer,
    )


def _is_balance_row(row: dict[str, str], label: str) -> bool:
    return row["Description"] == label and not row["Date"] and not row["Amount"]


class _Totals(NamedTuple):
    opening: Decimal
    closing: Decimal


def _cells(table: SourceTable) -> list[dict[str, str]]:
    return [dict(zip(table.header, row, strict=False)) for row in table.rows]


def _totals(table: SourceTable) -> _Totals | None:
    """The printed balances when opening + entries = closing, else None."""
    rows = _cells(table)
    if len(rows) < 3 or "Balance" not in table.header:
        return None
    if not (_is_balance_row(rows[0], OPENING) and _is_balance_row(rows[-1], CLOSING)):
        return None
    opening, closing = (parse_amount(r["Balance"]) for r in (rows[0], rows[-1]))
    amounts = [parse_amount(r["Amount"]) for r in rows[1:-1]]
    known = [a for a in amounts if a is not None]
    if opening is None or closing is None or len(known) != len(amounts):
        return None
    return _Totals(opening, closing) if opening + sum(known) == closing else None


def _chains(pages: list[DocPage], totals: list[_Totals]) -> bool:
    """Every statement starts at the balance the one before ended with, and none ended before that one began."""
    days = [[row["Date"] for row in _cells(p.tables[0]) if row["Date"]] for p in pages]
    return all(a.closing == b.opening for a, b in itertools.pairwise(totals)) and all(
        min(a) <= max(b) for a, b in itertools.pairwise(days)
    )


def _without_balance_rows(page: DocPage, *, opening: bool, closing: bool) -> DocPage:
    """``page`` without the opening / closing row named; the kept rows keep their source row numbers."""
    [table] = page.tables
    start, stop = int(opening), len(table.rows) - int(closing)
    numbers = [table.row_number(i) for i in range(start, stop)]
    return replace(page, tables=[replace(table, rows=table.rows[start:stop], row_numbers=numbers)])


def _dates_ascend(pages: list[DocPage]) -> bool:
    days = [row["Date"] for p in pages for row in _cells(p.tables[0]) if row["Date"]]
    return days == sorted(days)


def join_statements(pages: list[DocPage]) -> list[DocPage]:
    """Consecutive statements of one account read as one: only the first opening and the last closing row stay.

    Only when every statement names the same account and currency, adds up by itself (errors in two statements could
    cancel out) and starts at the balance where the one before ended, in the one direction the dates allow. Otherwise
    ``pages`` is returned unchanged and the gates judge it. A file with the newest statement first is put in time
    order when that sorts its rows."""
    filled = [p for p in pages if p.tables]
    if len(filled) < 2 or len({(p.account, p.currency) for p in filled}) != 1 or not filled[0].account:
        return pages
    if accounts_named(filled) > 1:
        return pages
    totals = [t for p in filled if (t := _totals(p.tables[0])) is not None]
    if len(totals) != len(filled):
        return pages
    forward, backward = _chains(filled, totals), _chains(filled[::-1], totals[::-1])
    if forward == backward:
        return pages
    first, last = (filled[0], filled[-1]) if forward else (filled[-1], filled[0])
    joined = [_without_balance_rows(p, opening=p is not first, closing=p is not last) if p.tables else p for p in pages]
    newest_first = first is not filled[0] and _dates_ascend([p for p in joined[::-1] if p.tables])
    return joined[::-1] if newest_first else joined


def join_accounts(pages: list[DocPage]) -> list[DocPage]:
    """``join_statements`` for each account of a file with several. Each account keeps its places in the file."""
    groups = account_groups(pages)
    if not groups:
        return join_statements(pages)
    joined = {p.number: (g.pages, join_statements(g.pages)) for g in groups for p in g.pages}
    printed = {p.number: p.currency for p in pages}
    out = []
    for p in pages:
        before, after = joined.get(p.number, ([p], [p]))
        page = after[[b.number for b in before].index(p.number)]
        out.append(replace(page, currency=printed[page.number]))
    return out
