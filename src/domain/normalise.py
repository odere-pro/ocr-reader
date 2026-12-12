"""Typed transactions from mapped raw rows: dates, amounts, signs, currency, order, ids. Pure and deterministic."""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from domain.date_checks import MAX_LISTED, check_dates
from domain.left_out import PendingRow, UndatedRow, UnmappedTable, undated_row
from domain.mapping import ColumnMapping, RawRow
from domain.printed_balances import lines_newest_first, settle_printed
from domain.report import BalanceCheck, DateCheck, NormalisationInfo, Transaction
from domain.unsigned import fix_unsigned
from domain.values import (
    amount_currency,
    currency_code,
    infer_date_format,
    infer_decimal_mark,
    money,
    normalize_text,
    parse_amount,
    parse_date,
    parse_date_with,
)

_OPENING_RE = re.compile(r"(?i)ingående saldo|opening balance|start(ing)? balance|saldo (vid|per) periodens? början|"
                         r"inngående saldo|anfangssaldo|alkusaldo|primo")  # fmt: skip
_CLOSING_RE = re.compile(r"(?i)utgående saldo|closing balance|end(ing)? balance|saldo (vid|per) periodens? slut|"
                         r"utgående balanse|endsaldo|loppusaldo|ultimo")  # fmt: skip
_DATEISH_RE = re.compile(r"\d{1,4}[-./ ]\d{1,2}|\d{8}|\d{1,2} [^\W\d_]{3,}")

AccountId = str | Mapping[int, str] | None
"""The account in the ids: one, or one per page."""


@dataclass
class Normalised:
    transactions: list[Transaction] = field(default_factory=list)
    info: NormalisationInfo = field(default_factory=NormalisationInfo)
    balance_check: BalanceCheck = field(default_factory=BalanceCheck)
    date_check: DateCheck = field(default_factory=DateCheck)
    parse_errors: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    """Summary and section lines, which have no date."""
    undated: list[UndatedRow] = field(default_factory=list)
    """Skipped lines with an amount and no known label."""
    pending: list[PendingRow] = field(default_factory=list)
    """Skipped lines that are not booked yet."""
    unmapped: list[UnmappedTable] = field(default_factory=list)
    """Tables with dated rows that the recipe cannot map."""
    break_pages: set[int] = field(default_factory=set)
    """Pages that hold a row where the balance chain breaks."""
    opening_balance: Decimal | None = None
    closing_balance: Decimal | None = None
    printed_opening: Decimal | None = None
    """Read from an opening-balance line, not derived."""
    printed_closing: Decimal | None = None
    opening_lines: set[tuple[int, Decimal]] = field(default_factory=set)
    """Every opening line read, as rows read before it and balance. Pages repeat carried balances."""
    closing_lines: set[tuple[int, Decimal]] = field(default_factory=set)
    currency: str | None = None
    unverified_signs: int = 0
    """Rows whose sign is a guess: an unsigned export where no opening balance explains row 1."""

    @property
    def openings(self) -> set[Decimal]:
        return {balance for _, balance in self.opening_lines}

    @property
    def closings(self) -> set[Decimal]:
        return {balance for _, balance in self.closing_lines}


@dataclass
class _Row:
    raw: RawRow
    booking: date
    value: date | None
    amount: Decimal
    balance: Decimal | None
    currency: str | None


_MONEY_FIELDS = ("amount", "debit", "credit", "balance")


def _transaction_id(key: str, n: int) -> str:
    """The first 16 hex characters of sha256 over the account, booking date, amount, description and ``n``.

    ``n`` counts equal keys in this statement (1, 2, ...). The id is stable for the same statement. A partial export
    that drops an earlier duplicate renumbers the later ones. The balance is not part of the id.
    """
    return hashlib.sha256(f"{key}|{n}".encode()).hexdigest()[:16]


def _column(rows: list[RawRow], f: str) -> list[str]:
    return [r.values.get(f, "") for r in rows if r.values.get(f, "").strip()]


def normalise(
    rows: list[RawRow],
    mapping: ColumnMapping,
    *,
    account: AccountId = None,
    default_currency: str | None = None,
    day_first: bool = True,
    period: tuple[date, date] | None = None,
) -> Normalised:
    out = Normalised()
    info = out.info

    date_fmt = {
        f: mapping.date_formats.get(f) or infer_date_format(_column(rows, f), day_first=day_first)
        for f in ("booking_date", "value_date")
    }
    info.date_formats = {f: v for f, v in date_fmt.items() if v}
    money_values = [v for f in _MONEY_FIELDS for v in _column(rows, f)]
    decimal = mapping.decimal_mark or infer_decimal_mark(money_values) or "."
    info.decimal_mark = decimal
    info.sign_convention = mapping.sign_convention
    fmt = _Formats(date_fmt, decimal, {m.lower() for m in mapping.debit_markers}, mapping.sign_convention)

    typed: list[_Row] = []
    for r in rows:
        if (t := _typed_row(r, fmt, out, len(typed))) is not None:
            typed.append(t)
    headers = [h for h, t in zip(mapping.header, mapping.targets, strict=False) if t in _MONEY_FIELDS]
    _set_currency(typed, out, amount_currency(money_values), default_currency, amount_currency(headers))
    fix_unsigned(typed, out)
    _order(typed, out)
    settle_printed(typed, out)
    check_dates(typed, out, period)
    _add_transactions(typed, out, account)
    _derive_balances(out)
    return out


@dataclass
class _Formats:
    """Per-statement parsing choices: date format per date field, decimal mark, debit markers, sign convention."""

    dates: dict[str, str | None]
    decimal: str
    debit_markers: set[str]
    convention: str


def _typed_row(r: RawRow, fmt: _Formats, out: Normalised, at: int) -> _Row | None:
    """The typed row, or None for a summary line or a row that fails to parse (recorded on ``out``). ``at`` rows were
    read before it."""
    v = r.values
    where = f"page {r.page} row {r.row}"
    booking_raw = v.get("booking_date", "").strip()
    booking = _date(booking_raw, fmt.dates["booking_date"])
    if booking is None:
        if not booking_raw or not _DATEISH_RE.search(booking_raw):
            _summary_line(out, r, fmt, at)
        else:
            out.parse_errors.append(f"{where}: booking_date {booking_raw!r}")
        return None

    amount = _amount(v, fmt.decimal, fmt.debit_markers, fmt.convention)
    if amount is None:
        out.parse_errors.append(f"{where}: amount {v.get('amount') or v.get('debit') or v.get('credit')!r}")
        return None
    balance = parse_amount(v["balance"], fmt.decimal) if v.get("balance") else None
    if v.get("balance") and balance is None:
        out.parse_errors.append(f"{where}: balance {v['balance']!r}")
    value_raw = v.get("value_date", "").strip()
    value = _date(value_raw, fmt.dates["value_date"]) if value_raw else None
    if value_raw and value is None:
        out.parse_errors.append(f"{where}: value_date {value_raw!r}")
    currency, is_known = currency_code(v.get("currency", ""))
    if not is_known:
        out.parse_errors.append(f"{where}: currency {v['currency']!r}")
    return _Row(r, booking, value, money(amount), None if balance is None else money(balance), currency)


def _set_currency(
    typed: list[_Row], out: Normalised, embedded: str | None, default: str | None, header: str | None
) -> None:
    """Currency: column → amounts → money column headers ("Saldo SEK") → caller default (statement / bank registry)."""
    if any(t.currency for t in typed):
        out.info.currency_source = "column"
    elif embedded:
        out.info.currency_source = "amount"
    elif header:
        out.info.currency_source = "header"
    elif default:
        out.info.currency_source = "statement"
    out.currency = embedded or header or default
    codes = {t.currency for t in typed if t.currency}
    if len(codes) == 1:
        out.currency = codes.pop()


def _add_transactions(typed: list[_Row], out: Normalised, account: AccountId) -> None:
    seen: Counter[str] = Counter()
    for i, t in enumerate(typed):
        before = typed[i - 1].balance if i else out.printed_opening
        verified = None if t.balance is None or before is None else before + t.amount == t.balance
        description = normalize_text(t.raw.values.get("description"))
        own = account.get(t.raw.page) if isinstance(account, Mapping) else account
        key = f"{own or ''}|{t.booking.isoformat()}|{t.amount:.2f}|{description}"
        seen[key] += 1
        tid = _transaction_id(key, seen[key])
        out.transactions.append(
            Transaction(
                transaction_id=tid,
                booking_date=t.booking,
                value_date=t.value,
                description=description,
                description_raw=t.raw.values.get("description", ""),
                amount=t.amount,
                currency=t.currency or out.currency,
                balance=t.balance,
                counterparty=normalize_text(t.raw.values.get("counterparty")) or None,
                reference=normalize_text(t.raw.values.get("reference")) or None,
                bank_reference=normalize_text(t.raw.values.get("bank_reference")) or None,
                source_page=t.raw.page,
                source_row=t.raw.row,
                balance_verified=verified,
                extra={k: normalize_text(x) for k, x in t.raw.extra.items()},
                raw=list(t.raw.cells),
            )
        )


def _derive_balances(out: Normalised) -> None:
    """Opening and closing balance from the first and last transaction, when no balance line printed them."""
    if out.transactions and out.opening_balance is None:
        first = out.transactions[0]
        if first.balance is not None:
            out.opening_balance = money(first.balance - first.amount)
    if out.transactions and out.closing_balance is None and out.transactions[-1].balance is not None:
        out.closing_balance = out.transactions[-1].balance


def _date(value: str, fmt: str | None) -> date | None:
    if not value:
        return None
    return parse_date_with(value, fmt) if fmt else parse_date(value)


def _amount(v: dict[str, str], decimal: str, debit_markers: set[str], convention: str) -> Decimal | None:
    if convention in ("signed", "direction"):
        amount = parse_amount(v.get("amount", ""), decimal)
        if amount is None:
            return None
        if convention == "direction":
            marker = v.get("direction", "").strip().lower().rstrip(".")
            amount = -abs(amount) if marker in debit_markers else abs(amount)
        return amount
    debit = parse_amount(v["debit"], decimal) if v.get("debit") else None
    credit = parse_amount(v["credit"], decimal) if v.get("credit") else None
    if debit is None and credit is None:
        return None
    return abs(credit or Decimal(0)) - abs(debit or Decimal(0))


def _summary_line(out: Normalised, r: RawRow, fmt: _Formats, at: int) -> None:
    label = r.text
    value_raw = r.values.get("balance") or r.values.get("amount") or ""
    value = parse_amount(value_raw, fmt.decimal) if value_raw else None
    if value is not None and _OPENING_RE.search(label):
        out.opening_balance = out.printed_opening = value
        out.opening_lines.add((at, value))
    elif value is not None and _CLOSING_RE.search(label):
        out.closing_balance = out.printed_closing = value
        out.closing_lines.add((at, value))
    else:
        amount = _amount(r.values, fmt.decimal, fmt.debit_markers, fmt.convention)
        value_date = _date(r.values.get("value_date", ""), fmt.dates["value_date"])
        is_pending = bool(amount and value_date and r.values.get("description"))
        if row := undated_row(r, amount, is_pending=is_pending):
            out.undated.append(row)
        if amount and is_pending:
            balance = parse_amount(r.values.get("balance", ""), fmt.decimal)
            out.pending.append(PendingRow(r.page, at, amount, balance))
    out.skipped.append(f"page {r.page} row {r.row}: {label}")


def _links(rows: list[_Row], ascending: bool) -> list[int]:
    """Indexes i (1..n-1) where the balance chain breaks, for the given order."""
    breaks = []
    for i in range(1, len(rows)):
        prev, cur = (rows[i - 1], rows[i]) if ascending else (rows[i], rows[i - 1])
        if prev.balance is None or cur.balance is None or prev.balance + cur.amount != cur.balance:
            breaks.append(i)
    return breaks


def _order(rows: list[_Row], out: Normalised) -> None:
    """Oldest first. With balances the chain decides the source order, then the dates, then the places of the balance
    lines; without balances the dates do."""
    info, check = out.info, out.balance_check
    has_balance = sum(r.balance is not None for r in rows) >= 2
    if has_balance:
        asc, desc = _links(rows, True), _links(rows, False)
        start, end = rows[0].booking, rows[-1].booking
        tied = start <= end if start != end else not lines_newest_first(rows, out)
        ascending = tied if len(asc) == len(desc) else len(asc) < len(desc)
        breaks = asc if ascending else desc
    else:
        ascending = len(rows) < 2 or rows[0].booking <= rows[-1].booking
        breaks = []
    info.source_order = "ascending" if ascending else "descending"
    if not ascending:
        rows.reverse()
        breaks = sorted(len(rows) - i for i in breaks)
    if has_balance:
        check.links = len(rows) - 1
        check.breaks = len(breaks)
        check.pass_rate = round(1 - len(breaks) / check.links, 4) if check.links else 1.0
        out.break_pages = {rows[i].raw.page for i in breaks}
        check.details = [
            f"{r.booking} {normalize_text(r.raw.values.get('description'))} {r.amount} → {r.balance} "
            f"(page {r.raw.page} row {r.raw.row})"
            for r in (rows[i] for i in breaks[:MAX_LISTED])
        ]
