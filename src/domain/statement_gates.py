"""Gates over the statements of one file: they are of one account, in one currency, and no row counts twice. Pure."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from decimal import Decimal

from domain.document import DocPage
from domain.ibans import iban_valid
from domain.mapping import RawRow
from domain.report import Gate, Transaction

MULTI_ACCOUNT = "multi_account"
STATEMENTS_DISTINCT = "statements_distinct"
OPENING_LABEL = "Opening balance"
"""Description of the printed opening balance row of a bank file."""


def _named(page: DocPage) -> bool:
    """Only bank files say whose statement a page is."""
    return bool(page.account or page.currency)


def accounts_named(pages: Sequence[DocPage]) -> int:
    """How many accounts the pages name. One number kept by two banks is two; an IBAN is one whatever its bank code."""
    bics: dict[str, set[str]] = defaultdict(set)
    for p in pages:
        if p.account:
            bics[p.account] |= {p.bic[:8]} if p.bic and not iban_valid(p.account) else set()
    return sum(max(1, len(b)) for b in bics.values())


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def multi_account_gates(pages: Sequence[DocPage], transactions: Sequence[Transaction] = ()) -> list[Gate]:
    """A failed gate when a file's statements name two accounts or currencies, only some name one, or their rows are
    in two currencies: one report cannot hold both. Nothing otherwise. Counts only, never an account number. Page 1
    counts without rows too: the report's account is read from it. Pages that name nothing (PDF, CSV) may hold rows in
    two currencies on one page only."""
    used = [p for i, p in enumerate(pages) if i == 0 or p.tables]
    filled = [p for p in pages if p.tables]
    accounts = accounts_named(used)
    codes = {p.currency for p in used if p.currency}
    if len(filled) > 1 or any(_named(p) for p in filled):
        codes |= {t.currency for t in transactions if t.currency}
    unknown = sum(not p.account for p in filled) if len(filled) > 1 and any(_named(p) for p in filled) else 0
    if max(accounts, len(codes)) < 2 and not unknown:
        return []
    detail = f"{_count(accounts, 'account', 'accounts')} and {_count(len(codes), 'currency', 'currencies')}"
    if unknown:
        detail += f" and {_count(unknown, 'statement of an unknown account', 'statements of an unknown account')}"
    return [Gate(name=MULTI_ACCOUNT, passed=False, detail=f"{detail} in one file: its rows are not one statement")]


def _dated(row: RawRow) -> bool:
    return any(ch.isdigit() for ch in row.values.get("booking_date", ""))


def _openings(rows: Sequence[RawRow], named: set[int]) -> int:
    """Statements that still print their own opening balance: ``join_statements`` leaves one in continuous ones."""
    return len(
        {r.page for r in rows if r.page in named and not _dated(r) and r.values.get("description") == OPENING_LABEL}
    )


def _repeated(rows: Sequence[RawRow], named: set[int]) -> set[int]:
    """Pages whose rows are all on another page too, or one of them with its reference. Of pages that name no account
    only equal ones count: two equal card payments may stand on two pages of a PDF."""
    by_page: dict[int, list[RawRow]] = defaultdict(list)
    for r in rows:
        if _dated(r):
            by_page[r.page].append(r)
    equal = Counter(tuple(sorted(r.text for r in page)) for page in by_page.values())
    seen = Counter(text for n, page in by_page.items() if n in named for text in {r.text for r in page})
    out = {n for n, page in by_page.items() if equal[tuple(sorted(r.text for r in page))] > 1}
    for n, page in by_page.items():
        twice = [r for r in page if n in named and seen[r.text] > 1]
        if len(twice) == len(page) or any(r.values.get("reference") or r.values.get("bank_reference") for r in twice):
            out.add(n)
    return out


def distinct_gates(
    rows: Sequence[RawRow], transactions: Sequence[Transaction], pages: Sequence[DocPage], *, verified: bool
) -> list[Gate]:
    """A failed gate when statements of one file repeat each other's rows, or do not continue each other (a gap next
    to a statement that nets to zero leaves every sum intact). Nothing otherwise. ``verified``: the printed balances
    prove the rows; then a repeated statement that moves the balance is a real one."""
    named = {p.number for p in pages if _named(p)}
    repeated = _repeated(rows, named)
    if verified and repeated:
        net: dict[int, Decimal] = defaultdict(Decimal)
        for t in transactions:
            net[t.source_page or 0] += t.amount
        repeated = {n for n in repeated if not net[n]}
    problems = [f"{len(repeated)} statement(s) or page(s) with rows of another one"] if repeated else []
    openings = _openings(rows, named)
    if openings > 1:
        problems.append(f"{openings} statements that do not continue each other")
    return [Gate(name=STATEMENTS_DISTINCT, passed=False, detail="; ".join(problems))] if problems else []
