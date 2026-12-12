"""ISO 20022 CAMT.053 bank-to-customer statement → grid. Deterministic: no model call.

ISO 20022 amounts are never negative: the sign is ``CdtDbtInd``. Entries that are pending, ``INFO`` or
``FUTR`` are not booked, so they are not in the balances either.
"""

from __future__ import annotations

import re
from collections import Counter
from decimal import Decimal
from typing import TYPE_CHECKING

from adapters.readers.bank_files import (
    CLOSING,
    OPENING,
    BankStatement,
    account_key,
    amount_text,
    bic_code,
    is_unreadable,
    unreadable,
    unreadable_date,
)

if TYPE_CHECKING:
    from xml.etree.ElementTree import Element

HEADER = ["Date", "Value date", "Description", "Amount", "Currency", "Reference", "Balance", "Bank reference"]
_MARKER = b"urn:iso:std:iso:20022:tech:xsd:camt.05"
_UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")
_UTF8_BOM = b"\xef\xbb\xbf"
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_AMOUNT_RE = re.compile(r"[0-9]{1,18}(?:\.[0-9]{0,8})?")


def sniff_head(data: bytes, size: int = 2048) -> bytes:
    """First ``size`` bytes as lower-case UTF-8: UTF-16 (BOM-marked) decoded, BOM and leading whitespace stripped."""
    if data.startswith(_UTF16_BOMS):
        data = data[: 2 * size + 2].decode("utf-16", errors="ignore").encode("utf-8", errors="ignore")
    elif data.startswith(_UTF8_BOM):
        data = data[len(_UTF8_BOM) :]
    return data.lstrip()[:size].lower()


def sniff(data: bytes) -> bool:
    """True when the first 2 KiB (after BOM and whitespace) hold a ``<Document>`` in a camt.05x namespace."""
    head = sniff_head(data)
    return b"<document" in head and _MARKER in head


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(el: Element, *path: str) -> Element | None:
    cur: Element | None = el
    for name in path:
        cur = next((c for c in cur if _local(c.tag) == name), None) if cur is not None else None
    return cur


def _text(el: Element, *path: str) -> str:
    node = _child(el, *path)
    return (node.text or "").strip() if node is not None else ""


def _date(el: Element, name: str) -> str:
    node = _child(el, name)
    if node is None:
        return ""
    value = _text(node, "Dt") or _text(node, "DtTm")
    return value[:10] if not value or _DATE_RE.match(value) else unreadable_date(value)


def _description(ntry: Element) -> str:
    parts: list[str] = []
    for tx in (n for d in ntry for n in d.iter() if _local(d.tag) == "NtryDtls" and _local(n.tag) == "TxDtls"):
        for party in ("Cdtr", "Dbtr"):
            name = _text(tx, "RltdPties", party, "Nm")
            if name:
                parts.append(name)
                break
        parts.extend(u.text.strip() for u in tx.iter() if _local(u.tag) == "Ustrd" and u.text and u.text.strip())
    if not parts:
        extra = _text(ntry, "AddtlNtryInf")
        if extra:
            parts.append(extra)
    return " ".join(parts)


_STMT_TAGS = {"Stmt", "Rpt", "Ntfctn"}
_OPENING_CODES = ("OPBD", "PRCD")
_CLOSING_CODES = ("CLBD",)


_PENDING = "PDNG"
_NOT_BOOKED = (_PENDING, "INFO", "FUTR")


def _signed(node: Element) -> str:
    """Amount of ``node`` signed by its own ``CdtDbtInd`` only; unreadable without a plain amount and CRDT or DBIT."""
    amount, direction = _text(node, "Amt").removeprefix("+"), _text(node, "CdtDbtInd").upper()
    if direction not in ("CRDT", "DBIT") or not _AMOUNT_RE.fullmatch(amount):
        return unreadable(f"{amount} {direction}")
    return f"-{amount_text(amount)}" if direction == "DBIT" else amount_text(amount)


def _value(text: str) -> Decimal | str:
    return text if is_unreadable(text) else Decimal(text)


def _balance(stmt: Element, codes: tuple[str, ...]) -> str | None:
    """Signed amount of the ``<Bal>`` whose type code is in ``codes``, in the order of ``codes``. Two different ones
    of one code are as unreadable as a broken one: both must fail, not count as "no balance printed"."""
    bals = [b for b in stmt if _local(b.tag) == "Bal"]
    for code in codes:
        texts = [_signed(b) for b in bals if _text(b, "Tp", "CdOrPrtry", "Cd").upper() == code]
        if texts:
            return texts[0] if len({_value(t) for t in texts}) == 1 else unreadable(f"{len(texts)} {code} balances")
    return None


def _balance_row(label: str, value: str) -> list[str]:
    return [unreadable_date(label) if is_unreadable(value) else "", "", label, "", "", "", value, ""]


def _status(ntry: Element) -> str:
    """``Sts``: text up to version 7, then ``Sts/Cd``. An entry of a statement without one is booked."""
    return (_text(ntry, "Sts", "Cd") or _text(ntry, "Sts", "Prtry") or _text(ntry, "Sts")).upper() or "BOOK"


def _entry_row(ntry: Element, status: str) -> list[str]:
    """The entry's row. What cannot be read stays as text the gates refuse: an entry is never left out or guessed."""
    amt = _child(ntry, "Amt")
    currency = amt.get("Ccy", "") if amt is not None else ""
    return [
        _date(ntry, "BookgDt") or unreadable_date(""),
        _date(ntry, "ValDt"),
        _description(ntry),
        _signed(ntry) if status == "BOOK" else unreadable(f"status {status}"),
        currency,
        _text(ntry, "NtryRef"),
        "",
        _text(ntry, "AcctSvcrRef"),
    ]


def _statement_grid(stmt: Element, entries: list[list[str]]) -> list[list[str]]:
    """Header + opening balance row + entry rows + closing balance row. Empty when there is no booked entry and the
    balance did not move; a balance that moved has entries this file does not show."""
    opening, closing = _balance(stmt, _OPENING_CODES), _balance(stmt, _CLOSING_CODES)
    if not entries and (opening is None or closing is None or _value(opening) == _value(closing)):
        return []
    rows = [list(HEADER)]
    if opening:
        rows.append(_balance_row(OPENING, opening))
    rows.extend(entries or [[unreadable_date(""), "", "balance moved without entries", "", "", "", "", ""]])
    if closing:
        rows.append(_balance_row(CLOSING, closing))
    return rows


def _statement(stmt: Element) -> BankStatement:
    entries = [(n, _status(n)) for n in stmt.iter() if _local(n.tag) == "Ntry"]
    skipped = Counter(status for _, status in entries if status in _NOT_BOOKED)
    grid = _statement_grid(stmt, [_entry_row(n, status) for n, status in entries if status not in _NOT_BOOKED])
    warnings = tuple(f"{n} entr{'y' if n == 1 else 'ies'} not booked ({status})" for status, n in skipped.items())
    codes = _currencies(stmt, grid)
    is_unclear = len(set().union(*codes)) > 1
    return BankStatement(
        grid,
        _account(stmt),
        _currency(codes),
        warnings,
        skipped[_PENDING],
        is_unclear=is_unclear,
        bic=_servicer(stmt),
    )


def _account(stmt: Element) -> str | None:
    return account_key(_text(stmt, "Acct", "Id", "IBAN") or _text(stmt, "Acct", "Id", "Othr", "Id"))


def _servicer(stmt: Element) -> str | None:
    """The BIC of the bank that keeps the account; the agents of an entry are not read."""
    bank = ("Acct", "Svcr", "FinInstnId")
    return bic_code(_text(stmt, *bank, "BICFI") or _text(stmt, *bank, "BIC"))


def _currencies(stmt: Element, grid: list[list[str]]) -> list[set[str]]:
    """The codes of ``Acct/Ccy``, of its balances and of its entries."""
    balances = {a.get("Ccy", "") for b in stmt if _local(b.tag) == "Bal" if (a := _child(b, "Amt")) is not None}
    entries = {row[HEADER.index("Currency")] for row in grid[1:]}
    return [{c.upper() for c in codes if c} for codes in ({_text(stmt, "Acct", "Ccy")}, balances, entries)]


def _currency(codes: list[set[str]]) -> str | None:
    """``Acct/Ccy``, else the one currency its balances are in, else the one its entries are in."""
    for known in codes:
        if known:
            return next(iter(known)) if len(known) == 1 else None
    return None


def read_statements(data: bytes) -> list[BankStatement]:
    """One statement per ``<Stmt>`` (also ``<Rpt>``, ``<Ntfctn>``), so accounts are never merged. Empty ones drop out,
    unless they have a warning. Entries that are not booked (``Sts``) are left out with a warning.

    Debit or credit comes from ``CdtDbtInd`` only: ISO 20022 gives the direction of a reversal entry there, so
    ``RvslInd`` never flips the sign. Opening (OPBD, else PRCD) and closing (CLBD) balances frame the entry rows."""
    from defusedxml import ElementTree as SafeET
    from defusedxml.common import DefusedXmlException

    try:
        root = SafeET.fromstring(data)
    except (SafeET.ParseError, DefusedXmlException) as exc:
        raise ValueError(f"not a readable CAMT.053 document: {exc}") from exc
    stmts = [e for e in root.iter() if _local(e.tag) in _STMT_TAGS] or [root]
    return [s for s in map(_statement, stmts) if s.grid or s.warnings]


def read_camt053_statements(data: bytes) -> list[list[list[str]]]:
    """The grids of ``read_statements``."""
    return [s.grid for s in read_statements(data) if s.grid]


def read_camt053(data: bytes) -> list[list[str]]:
    """Single grid: the header, then the rows of every statement. Balance rows appear only for one statement.

    Callers that must keep accounts apart use ``read_camt053_statements``."""
    grids = read_camt053_statements(data)
    if len(grids) == 1:
        return grids[0]
    rows = [list(HEADER)]
    for grid in grids:
        rows.extend(r for r in grid[1:] if r[2] not in {OPENING, CLOSING})
    return rows
