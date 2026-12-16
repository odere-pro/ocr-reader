from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from decimal import Decimal

from domain.kernel.report import Gate, Transaction
from domain.kernel.values import iban_valid
from domain.tables.document import DocPage
from domain.tables.mapping import RawRow

MULTI_ACCOUNT = "multi_account"
STATEMENTS_DISTINCT = "statements_distinct"
OPENING_LABEL = "Opening balance"


def _named(page: DocPage) -> bool:
    return bool(page.account or page.currency)


def accounts_named(pages: Sequence[DocPage]) -> int:
    bics: dict[str, set[str]] = defaultdict(set)
    for p in pages:
        if p.account:
            bics[p.account] |= {p.bic[:8]} if p.bic and not iban_valid(p.account) else set()
    return sum(max(1, len(b)) for b in bics.values())


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def multi_account_gates(pages: Sequence[DocPage], transactions: Sequence[Transaction] = ()) -> list[Gate]:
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
    return len(
        {r.page for r in rows if r.page in named and not _dated(r) and r.values.get("description") == OPENING_LABEL}
    )


def _repeated(rows: Sequence[RawRow], named: set[int]) -> set[int]:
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
