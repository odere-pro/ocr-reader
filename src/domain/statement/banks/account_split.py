from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace

from domain.kernel.report import AccountInfo, Gate
from domain.kernel.values import iban_valid, valid_ibans
from domain.statement.banks.statement_gates import STATEMENTS_DISTINCT, accounts_named
from domain.tables.document import DocPage
from domain.tables.mapping import RawRow

MAX_ACCOUNTS = 50
MIN_ACCOUNT_CHARS = 6

Key = tuple[str, str | None]


@dataclass(frozen=True)
class AccountGroup:
    pages: list[DocPage]
    account: AccountInfo
    id_keys: dict[int, str]


def _codes(pages: Sequence[DocPage]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = defaultdict(set)
    for p in pages:
        out[p.account or ""] |= {p.currency} if p.currency else set()
    return out


def _key(page: DocPage, codes: dict[str, set[str]]) -> Key | None:
    known = codes.get(page.account or "", set())
    if page.account is None or (page.currency is None and len(known) > 1):
        return None
    return page.account, page.currency or next(iter(known), None)


def _grouped(pages: Sequence[DocPage]) -> dict[Key, list[DocPage]] | None:
    filled = [p for p in pages if p.tables]
    if any(p.is_unclear for p in pages) or accounts_named(pages) > len({p.account for p in pages if p.account}):
        return None
    codes = _codes(filled)
    groups: dict[Key, list[DocPage]] = {}
    for p in filled:
        if (key := _key(p, codes)) is None:
            return None
        groups.setdefault(key, [])
    for p in pages:
        key = _key(p, codes)
        if key in groups:
            groups[key].append(replace(p, currency=key[1]))
        elif p.pending or p.warnings:
            return None
    return groups


def _account(page: DocPage, currency: str | None) -> AccountInfo:
    key = page.account or ""
    ibans = [key] if iban_valid(key) else valid_ibans(key)
    if len(ibans) == 1:
        return AccountInfo(iban=ibans[0], currency=currency)
    return AccountInfo(number=page.account_number or key, currency=currency)


def _plain(text: str) -> str:
    return "".join(filter(str.isalnum, text)).lstrip("0")


def _is_same(a: tuple[str, AccountInfo], b: tuple[str, AccountInfo]) -> bool:
    (key_a, info_a), (key_b, info_b) = a, b
    if info_a.iban and info_b.iban:
        return info_a.iban == info_b.iban
    if info_a.iban or info_b.iban:
        key_a, key_b = info_a.iban or info_a.number or "", info_b.iban or info_b.number or ""
    short, long = sorted((_plain(key_a), _plain(key_b)), key=len)
    return len(short) >= MIN_ACCOUNT_CHARS and (long.endswith(short) or long.startswith(short))


def _infos(groups: dict[Key, list[DocPage]]) -> list[AccountInfo] | None:
    infos = {key: _account(pages[0], key[1]) for key, pages in groups.items()}
    accounts = {key[0]: info for key, info in infos.items()}
    if len(accounts) > MAX_ACCOUNTS or len(groups) > MAX_ACCOUNTS:
        return None
    named = list(accounts.items())
    if any(_is_same(a, b) for i, a in enumerate(named) for b in named[:i]):
        return None
    numbers = [a.number for a in accounts.values() if a.number]
    shared = {n for n in numbers if numbers.count(n) > 1}
    return [i.model_copy(update={"number": k[0]}) if i.number in shared else i for k, i in infos.items()]


def account_groups(pages: Sequence[DocPage]) -> list[AccountGroup]:
    groups = _grouped(pages)
    if groups is None or len(groups) < 2 or (infos := _infos(groups)) is None:
        return []
    keys = _id_keys(pages)
    return [AccountGroup(p, info, keys) for p, info in zip(groups.values(), infos, strict=True)]


def _id_keys(pages: Sequence[DocPage]) -> dict[int, str]:
    return {p.number: f"{p.account}|{p.currency or ''}" for p in pages}


def only_account(pages: Sequence[DocPage]) -> AccountGroup | None:
    groups = _grouped(pages)
    if groups is None or len(groups) != 1:
        return None
    [(key, own)] = groups.items()
    return AccountGroup(own, _account(own[0], key[1]), _id_keys(pages))


def own_iban(page: DocPage) -> str | None:
    return _account(page, None).iban if page.account else None


def _entries(rows: Sequence[RawRow]) -> tuple[str, ...]:
    dated = [r for r in rows if any(ch.isdigit() for ch in r.values.get("booking_date", ""))]
    has_reference = any(r.values.get("reference") or r.values.get("bank_reference") for r in dated)
    return tuple(sorted(r.text for r in dated)) if has_reference or len(dated) > 1 else ()


def repeated_accounts(accounts: Sequence[Sequence[RawRow]]) -> dict[int, Gate]:
    out: dict[int, Gate] = {}
    seen: set[tuple[str, ...]] = set()
    for i, rows in enumerate(accounts):
        entries = _entries(rows)
        if entries and entries in seen:
            out[i] = Gate(name=STATEMENTS_DISTINCT, passed=False, detail="its rows are those of an earlier account")
        seen.add(entries)
    return out
