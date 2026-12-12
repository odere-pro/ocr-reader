"""SWIFT MT940 → ``Document``: ``:60F:`` opening, ``:61:``/``:86:`` entries, ``:62F:`` closing. No model calls.

Amounts are digits and a decimal comma, bounded, with nothing behind them that could be more of the number. A
broken tag is an entry or balance that would read as free text. What may follow a broken tag, with blanks
removed, is a value cut short, the start of a date, or an amount. A reversal of a credit takes money out
again. A reversal of a debit gives it back. A day that is not on the calendar is a value error. The message
state tracks: unclear means two accounts or two currencies in one message. Open means an opening balance was
read and no closing one since. ``pending`` is the last :61: row, waiting for its :86: details. ``running`` is
opening plus entries, only to word the mismatch warning. A :86: below a balance is about the statement. A row
with no amount stays as text that is no date and no number, so the gates refuse it. When balances exist, :62F:
is mandatory, so a missing one means the message is cut off.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from adapters.readers.bank_files import (
    CLOSING,
    OPENING,
    account_key,
    bic_code,
    iban_currency,
    money_text,
    unreadable,
    unreadable_date,
)
from adapters.readers.text import decode
from domain.document import DocPage, Document, SourceTable

HEADER = ["Date", "Value date", "Description", "Amount", "Balance", "Reference", "Bank reference"]
_TAG_RE = re.compile(r"^:(\d{2}[A-Z]?):(.*)$")
_AMOUNT = r"([0-9]{1,18}(?:,[0-9]{0,8})?)"
_BALANCE_RE = re.compile(rf"^([CD])([0-9]{{6}})([A-Z]{{3}}){_AMOUNT}$")
_ENTRY_RE = re.compile(rf"^([0-9]{{6}})([0-9]{{4}})?(RC|RD|C|D)[A-Z]?{_AMOUNT}(?=\s*(?:[A-Z]|$))")
_REFERENCES_RE = re.compile(r"[,0-9]\s*[NFS][A-Z0-9]{3}((?:(?!//).){0,16})(?://(.{0,16}))?$")
_INDENT_RE = re.compile(r"^[ \t﻿]+(?=:[0-9]{2}[A-Z]?:)")
_BROKEN_TAG_RE = re.compile(r"^\s*(?::\s*)?6[0-2][FM]?\s*:")
_VALUE_RE = re.compile(r"[CDR]{0,2}\d*$|\d\d|(?:\D*\d){6}|.*\d[.,]")
_BALANCE_TAGS = ("60", "62", "64", "65")
_BLOCK_START_RE = re.compile(r"\{4:[ \t]*(?=:[0-9]{2}[A-Z]?:)")
_TRAILER_RE = re.compile(r"-\}.*$|\}$")
_SIGN = {"C": 1, "RD": 1, "D": -1, "RC": -1}


def _tag_present(text: str, *tags: str) -> bool:
    return any(re.search(rf"^:{t}:", text, re.MULTILINE) for t in tags)


def sniff(data: bytes) -> bool:
    """True for SWIFT MT940 text: ``:20:`` and ``:25:`` plus an opening balance or an entry, each at line start."""
    if not data:
        return False
    try:
        head = decode(data[:8192])[0]
    except Exception:
        return False
    head = head.lstrip("﻿ \t\r\n")
    return _tag_present(head, "20") and _tag_present(head, "25") and _tag_present(head, "60F", "60M", "61")


def _amount(text: str) -> Decimal:
    return Decimal(text.replace(",", "."))


def _ymd(yymmdd: str) -> date:
    return date(2000 + int(yymmdd[:2]), int(yymmdd[2:4]), int(yymmdd[4:6]))


def _entry_date(value: date, mmdd: str | None) -> date:
    if not mmdd:
        return value
    month, day = int(mmdd[:2]), int(mmdd[2:])
    year = value.year
    if month - value.month > 6:
        year -= 1
    elif value.month - month > 6:
        year += 1
    return date(year, month, day)


def _balance(field: str) -> tuple[Decimal, str] | None:
    m = _BALANCE_RE.match(field.strip())
    if not m:
        return None
    value = _amount(m.group(4))
    return (-value if m.group(1) == "D" else value), m.group(3)


def _fields(block: list[str]) -> list[tuple[str, list[str]]]:
    """Tag blocks of one statement: continuation lines (no leading ``:tag:``) belong to the previous tag."""
    out: list[tuple[str, list[str]]] = []
    for line in block:
        m = _TAG_RE.match(line)
        if m:
            out.append((m.group(1), [m.group(2)]))
        elif out and line.strip() and line.strip() != "-":
            out[-1][1].append(line)
    return out


def _references(line: str) -> list[str]:
    """[customer reference, bank reference] behind the amount: ``NTRFcustomer//bank``; ``NONREF`` says there is none."""
    m = _REFERENCES_RE.search(line)
    found = (m.group(1), m.group(2) or "") if m else ("", "")
    return ["" if ref.strip() == "NONREF" else ref.strip() for ref in found]


def _read_entry(line: str) -> tuple[str, str, Decimal | None]:
    """(booking date, value date, signed amount) of a ``:61:`` line; no amount when any of them cannot be read."""
    m = _ENTRY_RE.match(line)
    try:
        if m:
            value = _ymd(m.group(1))
            booked = _entry_date(value, m.group(2))
            return booked.isoformat(), value.isoformat(), _SIGN[m.group(3)] * _amount(m.group(4))
    except ValueError:
        pass
    return "", "", None


def _is_broken_tag(tag: str, line: str) -> bool:
    """A line below ``tag`` that may be an entry or balance. Only a ``:86:`` holds free text, such as "61:2 bar"."""
    m = _BROKEN_TAG_RE.match(line)
    if m is None or tag != "86" or line.lstrip().startswith(":"):
        return m is not None
    return _VALUE_RE.match("".join(line[m.end() :].split())) is not None


class _Statement:
    """One statement's fields folded into preamble lines, entry rows and warnings."""

    def __init__(self) -> None:
        self.warnings: list[str] = []
        self.preamble: list[str] = []
        self.opening: Decimal | None = None
        self.closing: Decimal | None = None
        self.account: str | None = None
        self.bic: str | None = None
        self.currency: str | None = None
        self.is_unclear = False
        self.is_open = False
        self.rows: list[list[str]] = []
        self.pending: list[str] | None = None
        self.running: Decimal | None = None

    def feed(self, tag: str, lines: list[str]) -> None:
        first = lines[0]
        self.warnings += [f"unreadable line {ln.strip()[:40]!r}" for ln in lines[1:] if _is_broken_tag(tag, ln)]
        if tag.startswith(_BALANCE_TAGS):
            self.pending = None
        if tag in ("25", "25P"):
            self._account(first)
        if tag in ("20", "25", "28C"):
            self.preamble.append(f"{tag}: {first.strip()}")
        elif tag in ("60F", "60M"):
            self._opening(first)
        elif tag == "61":
            self._entry(first)
        elif tag == "86":
            self._details(lines)
        elif tag in ("62F", "62M"):
            self._closing(first)

    def _account(self, first: str) -> None:
        """``BIC/account``: the bank is no part of the account. Nothing after the slash is no account."""
        bank, slash, rest = first.partition("/")
        bic = bic_code(bank) if slash else None
        account = account_key(rest if bic else first) if not slash or account_key(rest) else None
        if code := iban_currency("".join((rest if bic else first).split()).upper()):
            self.currency = self._one_currency(code)
        is_other_bank = bool(self.bic and bic and bic[:8] != self.bic[:8])
        self.bic = self.bic or bic
        if is_other_bank or (self.account and account != self.account):
            self.warnings.append("two accounts in one message")
            self.is_unclear = True
        self.account = self.account or account

    def _opening(self, first: str) -> None:
        bal = _balance(first)
        if bal is None:
            self.warnings.append(f"unreadable opening balance {first.strip()!r}")
        elif self.opening is None:
            self.opening, self.currency = bal[0], self._one_currency(bal[1])
            self.running = self.opening + (self.running or Decimal(0))
            self.preamble.append(f"opening balance: {money_text(self.opening)} {self.currency}")
        elif self.is_open or bal != (self.closing, self.currency):
            self.warnings.append("a second opening balance that does not continue the first closing balance")
        self.is_open = True

    def _one_currency(self, code: str) -> str:
        if self.currency and code != self.currency:
            self.warnings.append("two currencies in one message")
            self.is_unclear = True
        return self.currency or code

    def _entry(self, first: str) -> None:
        booked, value, amount = _read_entry(first.strip())
        if amount is None:
            self.warnings.append(f"unreadable :61: line {first.strip()!r}")
            self.pending = [unreadable_date(""), "", "", unreadable(first.strip()), "", "", ""]
        else:
            self.running = (self.running or Decimal(0)) + amount
            self.pending = [booked, value, "", money_text(amount), "", *_references(first.strip())]
        self.rows.append(self.pending)

    def _details(self, lines: list[str]) -> None:
        if self.pending is not None:
            self.pending[2] = " ".join(s.strip() for s in lines if s.strip())
            self.pending = None

    def _closing(self, first: str) -> None:
        bal = _balance(first)
        if bal is None:
            self.warnings.append(f"unreadable closing balance {first.strip()!r}")
            return
        if self.closing is not None and not self.is_open and bal[0] != self.closing:
            self.warnings.append("two closing balances")
        self.is_open = False
        self.closing, self.currency = bal[0], self._one_currency(bal[1])
        self.preamble.append(f"closing balance: {money_text(self.closing)} {bal[1]}")

    def finish(self) -> None:
        """Printed-balance lines in the shape the normaliser reads as the statement's opening and closing, not as
        transactions: opening + sum(entries) is then checked against the stated :62F:, never a computed balance."""
        if not self.rows:
            if self.opening is not None and self.closing is not None and self.opening != self.closing:
                self.warnings.append("balance moved without entries")
            return
        if self.opening is not None:
            self.rows.insert(0, ["", "", OPENING, "", money_text(self.opening), "", ""])
        if self.closing is not None:
            self.rows.append(["", "", CLOSING, "", money_text(self.closing), "", ""])
            if self.opening is not None and self.running != self.closing:
                self.warnings.append(
                    f"closing balance {money_text(self.closing)} does not match opening + entries "
                    f"{money_text(self.running or Decimal(0))}"
                )


def _statement(block: list[str]) -> _Statement:
    statement = _Statement()
    for tag, lines in _fields(block):
        statement.feed(tag, lines)
    return statement


def _statement_page(number: int, statement: _Statement) -> DocPage:
    statement.finish()
    rows = statement.rows
    tables = [SourceTable(page=number, index=1, header=list(HEADER), rows=rows)] if rows else []
    text = "\n".join(statement.preamble)
    return DocPage(
        number=number,
        method="text",
        text=text,
        tables=tables,
        warnings=statement.warnings,
        account=statement.account,
        currency=statement.currency,
        is_unclear=statement.is_unclear,
        bic=statement.bic,
    )


def read_mt940(data: bytes) -> Document:
    text, _ = decode(data)
    text = _BLOCK_START_RE.sub("{4:\n", text.replace("\r\n", "\n").replace("\r", "\n"))
    blocks: list[list[str]] = []
    for raw in text.split("\n"):
        line = _INDENT_RE.sub("", raw)
        line = _TRAILER_RE.sub("", line) if "}" in line else line
        if line.startswith(":20:") or (not blocks and _TAG_RE.match(line)):
            blocks.append([])
        if blocks:
            blocks[-1].append(line)
    statements = [_statement(b) for b in blocks]
    has_balances = any(s.opening is not None or s.closing is not None for s in statements)
    for s in statements:
        if has_balances and s.closing is None:
            s.warnings.append("no readable closing balance")
    return Document(pages=[_statement_page(i, s) for i, s in enumerate(statements, start=1)])
