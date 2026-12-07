"""Serialise a ``StatementReport`` to CSV: the standard schema, a wide variant, and bank export dialects. Pure."""

from __future__ import annotations

import csv
import io
import json
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

from domain.report import CSV_COLUMNS, StatementReport, Transaction
from domain.values import money


def _dec(value: Decimal | None, mark: str = ".") -> str:
    return "" if value is None else f"{money(value):f}".replace(".", mark)


_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")
# Unicode categories: control and format characters (U+200B, a BOM), and marks that need a letter before them.
_INVISIBLE = ("Cc", "Cf", "Mn", "Me")
_FILLERS = tuple(map(chr, (0x115F, 0x1160, 0x2800, 0x3164, 0xFFA0)))  # letters and a symbol that show nothing


def _first_visible(value: str) -> str:
    """The first character that shows, in its plain form (a fullwidth "=" counts as "="); "" when there is none."""
    for ch in value:
        if not ch.isspace() and ch not in _FILLERS and unicodedata.category(ch) not in _INVISIBLE:
            return unicodedata.normalize("NFKC", ch)[:1]
    return ""


def _runs_as_formula(text: str) -> bool:
    # Spreadsheets skip leading whitespace and invisible characters, so " =1+1" still runs as a formula.
    return bool(text) and (text[0] in _FORMULA_PREFIXES or _first_visible(text) in _FORMULA_PREFIXES)


def _safe_text(value: str) -> str:
    """Neutralise spreadsheet formula injection (CWE-1236) in a text cell; non-strings pass through.

    A leading run of "'" is skipped: one more "'" is added only when the rest runs as a formula.
    That keeps the quote reversible by `plain_text`.
    """
    if not isinstance(value, str) or not value:
        return value
    return f"'{value}" if _runs_as_formula(value.lstrip("'")) else value


def plain_text(cell: str) -> str:
    """Undo `_safe_text`: drop one leading "'" only when `_safe_text` of the rest gives the cell back."""
    if isinstance(cell, str) and cell.startswith("'") and _safe_text(cell[1:]) == cell:
        return cell[1:]
    return cell


def _standard_row(t: Transaction, report: StatementReport, source_file: str) -> dict[str, str]:
    account = report.account_of(t)
    return {
        "transaction_id": _safe_text(t.transaction_id),
        "booking_date": t.booking_date.isoformat(),
        "value_date": t.value_date.isoformat() if t.value_date else "",
        "description": _safe_text(t.description),
        "amount": _dec(t.amount),
        "currency": _safe_text(t.currency or ""),
        "balance": _dec(t.balance),
        "counterparty": _safe_text(t.counterparty or ""),
        "reference": _safe_text(t.reference or ""),
        "bank": _safe_text(report.bank.name or ""),
        "account": _safe_text(account.iban or account.number or ""),
        "source_file": _safe_text(source_file),
        "source_page": str(t.source_page or ""),
        "source_row": str(t.source_row or ""),
        "extra": _safe_text(json.dumps(t.extra, ensure_ascii=False, sort_keys=True)) if t.extra else "",
        "bank_reference": _safe_text(t.bank_reference or ""),
    }


def standard_csv(report: StatementReport, source_file: str = "") -> str:
    buf = io.StringIO()
    fieldnames: list[str] = list(CSV_COLUMNS)
    writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    for t in report.transactions:
        writer.writerow(_standard_row(t, report, source_file))
    return buf.getvalue()


HOST_COLUMNS = (*CSV_COLUMNS, "bank_key", "description_raw", "account_number", "raw")


def host_csv(report: StatementReport, source_file: str = "") -> str:
    """Standard columns plus the fields a host app needs to keep its ids.

    Added: bank key, raw description, account number, raw cells. The account number is for the host only:
    the public `standard_csv` never holds it.
    """
    buf = io.StringIO()
    fieldnames: list[str] = list(HOST_COLUMNS)
    writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    for t in report.transactions:
        row = _standard_row(t, report, source_file)
        row["bank_key"] = _safe_text(report.bank.key or "")
        row["description_raw"] = _safe_text(t.description_raw)
        row["account_number"] = _safe_text(report.account_of(t).number or "")
        row["raw"] = _safe_text(json.dumps(t.raw, ensure_ascii=False))
        writer.writerow(row)
    return buf.getvalue()


def wide_csv(report: StatementReport, source_file: str = "") -> str:
    """Standard columns minus ``extra``, plus one ``extra.<name>`` column per extra field."""
    extra_names = sorted({k for t in report.transactions for k in t.extra})
    columns = [c for c in CSV_COLUMNS if c != "extra"] + [f"extra.{n}" for n in extra_names]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=columns, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    for t in report.transactions:
        row = _standard_row(t, report, source_file)
        row.update({f"extra.{n}": _safe_text(t.extra.get(n, "")) for n in extra_names})
        writer.writerow(row)
    return buf.getvalue()


@dataclass(frozen=True)
class Dialect:
    name: str
    delimiter: str
    decimal: str
    columns: tuple[tuple[str, str], ...]  # (output header, standard field)


DIALECTS = {
    "handelsbanken": Dialect(
        "handelsbanken",
        ";",
        ",",
        (
            ("Reskontradatum", "booking_date"),
            ("Transaktionsdatum", "value_date"),
            ("Text", "description"),
            ("Belopp", "amount"),
            ("Saldo", "balance"),
            ("Meddelande", "reference"),
        ),
    ),
}


def dialect_files(dialect: str, accounts: int) -> dict[str, int | None]:
    """File stem -> account index. A bank's own layout has no account column, so each of several accounts gets a file
    (counted from 1); None is the whole report."""
    return {f"{dialect}-{i + 1}": i for i in range(accounts)} if accounts > 1 else {dialect: None}


def dialect_csv(report: StatementReport, dialect: str | Dialect, account: int | None = None) -> str:
    """``account``: only the rows of that account index."""
    d = DIALECTS[dialect] if isinstance(dialect, str) else dialect
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=d.delimiter, lineterminator="\n")
    writer.writerow([h for h, _ in d.columns])
    for t in (t for t in report.transactions if account is None or t.account_index == account):
        row = []
        for _, f in d.columns:
            v = getattr(t, f)
            if isinstance(v, Decimal):
                row.append(_dec(v, d.decimal))
            elif v is None:
                # Value date missing: Handelsbanken-style exports repeat the booking date.
                row.append(t.booking_date.isoformat() if f == "value_date" else "")
            else:
                row.append(v.isoformat() if hasattr(v, "isoformat") else _safe_text(str(v)))
        writer.writerow(row)
    return buf.getvalue()
