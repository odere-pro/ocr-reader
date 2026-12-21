from __future__ import annotations

import html
import re
from decimal import Decimal

from adapters.readers.bank_files import BankStatement, account_key, amount_text, unreadable, unreadable_date
from adapters.readers.text import decode
from domain.kernel.errors import FileTooLarge

GRID_HEADER = ["Date", "Value date", "Description", "Amount", "Currency", "Reference", "Bank reference"]
ACCOUNT_TAGS = ("BANKID", "BROKERID", "ACCTID", "ACCTTYPE")
SNIFF_BYTES = 2048
MAX_TXNS = 100_000

_TOKEN_RE = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9_.]*)(?:\s[^<>]*)?/?>((?:[^<]|<(?![/!?A-Za-z]))*)")
_DATE_RE = re.compile(r"([0-9]{4})([0-9]{2})([0-9]{2})(?:[0-9]{4}|[0-9]{6})?(?![0-9])")
_AMOUNT_RE = re.compile(r"[+-]?(?![0-9]+,[0-9]{3}$)(?:[0-9]{1,18}(?:[.,][0-9]{0,8})?|[.,][0-9]{1,8})")
_ONCE = ("TRNAMT", "DTPOSTED")
_SPOILED = "CORRECTFITID"
_MARKUP_RE = re.compile(r"<!--(?P<comment>.*?)(?P<end>-->|\Z)|<!\[CDATA\[(?P<cdata>.*?)(?P<stop>\]\]>|\Z)", re.DOTALL)
_HIDDEN_RE = re.compile(r"</?(?:STMTTRN|(?:CC|INV)?STMTRS|BANKTRANLIST|INVBANKTRAN)\b", re.IGNORECASE)


def _plain_text(text: str) -> tuple[str, list[str]]:
    issues: list[str] = []

    def plain(m: re.Match[str]) -> str:
        cdata = m["cdata"]
        is_hiding = _HIDDEN_RE.search(m["comment"] if cdata is None else cdata) is not None
        if not (m["end"] or m["stop"]) or (cdata is not None and is_hiding):
            issues.append("comment or CDATA that may hide entries")
            return m[0]
        if cdata is not None:
            return html.escape(cdata, quote=False)
        if is_hiding:
            issues.append("comment or CDATA that may hide entries")
            return f"<{_SPOILED}>comment with an entry"
        return ""

    return _MARKUP_RE.sub(plain, text), issues[:1]


def sniff(data: bytes) -> bool:
    head = data[: SNIFF_BYTES * 2 + 2]
    if head[:2] in (b"\xff\xfe", b"\xfe\xff"):
        head = head.decode("utf-16", errors="ignore").encode("utf-8")
    head = head.removeprefix(b"\xef\xbb\xbf").lstrip()[:SNIFF_BYTES].upper()
    return head.startswith(b"OFXHEADER:") or (head.startswith(b"<") and b"<OFX>" in head)


def _date(value: str) -> str:
    m = _DATE_RE.match(value.strip())
    return f"{m[1]}-{m[2]}-{m[3]}" if m else ""


def _amount(value: str) -> str:
    text = value.strip()
    return amount_text(f"{Decimal(text.replace(',', '.')):f}") if _AMOUNT_RE.fullmatch(text) else unreadable(text)


def _row(txn: dict[str, str], curdef: str) -> list[str]:
    posted = txn.get("DTPOSTED") or txn.get("DTUSER", "")
    description = " ".join(p for p in (txn.get("NAME") or txn.get("PAYEE", ""), txn.get("MEMO", "")) if p)
    reference = txn.get("CHECKNUM") or txn.get("REFNUM", "")
    currency = (txn.get("CURSYM") or curdef).upper()
    amount = unreadable(f"{_SPOILED} {txn[_SPOILED]}") if _SPOILED in txn else _amount(txn.get("TRNAMT", ""))
    return [
        _date(posted) or unreadable_date(posted),
        _date(txn.get("DTUSER", "")),
        description,
        amount,
        currency,
        reference,
        txn.get("FITID", ""),
    ]


class _Block:
    def __init__(self) -> None:
        self.curdef = ""
        self.account: dict[str, str] = {}
        self.rows: list[list[str]] = []

    def statement(self) -> BankStatement:
        own, number = self.curdef.upper(), account_key(self.account.get("ACCTID", ""))
        key = "/".join(self.account.get(tag, "") for tag in ACCOUNT_TAGS) if number else ""
        is_unclear = any(row[GRID_HEADER.index("Currency")] not in ("", own) for row in self.rows)
        grid = [list(GRID_HEADER), *self.rows]
        return BankStatement(grid, account_key(key), own or None, number=number, is_unclear=is_unclear)


class _Issuer:
    def __init__(self) -> None:
        self.names: set[str] = set()
        self.path: list[str] = []
        self.is_done = False

    def feed(self, closing: bool, tag: str, value: str) -> None:
        if tag in (*_Statements.STATEMENTS, "STMTTRN"):
            self.is_done = True
        elif self.is_done:
            return
        elif tag in ("SONRS", "FI"):
            self._move(closing, tag)
        elif tag == "ORG" and not closing and value and self.path == ["SONRS", "FI"]:
            self.names.add(value)

    def _move(self, closing: bool, tag: str) -> None:
        if tag == "SONRS":
            self.path = [] if closing else [tag]
        elif self.path:
            self.path = ["SONRS"] if closing else ["SONRS", tag]

    @property
    def name(self) -> str | None:
        return next(iter(self.names)) if len(self.names) == 1 else None


class _Statements:
    STATEMENTS = ("STMTRS", "CCSTMTRS", "INVSTMTRS")
    LIST_ENDS = ("BANKTRANLIST", "INVBANKTRAN")
    ACCOUNT_FROM = ("BANKACCTFROM", "CCACCTFROM", "INVACCTFROM")
    CURRENCIES = ("CURRENCY", "ORIGCURRENCY")

    def __init__(self) -> None:
        self.blocks = [_Block()]
        self.count = 0
        self.txn: dict[str, str] | None = None
        self.in_account = False
        self.currency = ""
        self.is_ended = False

    def close(self) -> None:
        if self.txn is not None:
            self.count += 1
            if self.count > MAX_TXNS:
                raise FileTooLarge(f"more than {MAX_TXNS} transactions")
            self.blocks[-1].rows.append(_row(self.txn, self.blocks[-1].curdef))
        self.txn = None
        self.currency = ""

    def _entry(self, closing: bool) -> None:
        if closing and self.txn is None:
            self.txn = {"NAME": "entry without <STMTTRN>"}
        self.close()
        if not closing:
            self.txn = {}

    def feed(self, closing: bool, tag: str, value: str) -> None:
        if tag == "OFX":
            self.is_ended = closing
        elif tag == "STMTTRN":
            self._entry(closing)
        elif tag in self.STATEMENTS:
            self.close()
            self.blocks.append(_Block())
            self.in_account = False
        elif closing:
            if tag in self.LIST_ENDS:
                self.close()
            elif tag in self.ACCOUNT_FROM:
                self.in_account = False
            elif tag in self.CURRENCIES:
                self.currency = ""
        elif self.txn is not None:
            self._field(self.txn, tag, value)
        else:
            self._head(tag, value)

    def end(self, issues: list[str]) -> None:
        for issue in issues if self.is_ended else [*issues, "file ends before </OFX>"]:
            self.close()
            self.txn = {"NAME": issue}
        self.close()

    def _field(self, txn: dict[str, str], tag: str, value: str) -> None:
        if tag in self.CURRENCIES:
            self.currency = tag
        elif tag in _ONCE and tag in txn:
            txn[tag] = f"{txn[tag][:20]} / {value[:20]}"
        elif value and (tag != "CURSYM" or self.currency == "CURRENCY"):
            txn.setdefault(tag, value)

    def _head(self, tag: str, value: str) -> None:
        if tag in self.ACCOUNT_FROM:
            self.in_account = True
        elif tag == "CURDEF" and value:
            self.blocks[-1].curdef = value
        elif self.in_account and tag in ACCOUNT_TAGS and value:
            self.blocks[-1].account.setdefault(tag, value)


def read_statements(data: bytes) -> list[BankStatement]:
    text, issues = _plain_text(decode(data)[0])
    statements, issuer = _Statements(), _Issuer()
    for m in _TOKEN_RE.finditer(text):
        token = m[1] == "/", m[2].upper(), html.unescape(" ".join(m[3].split()))
        statements.feed(*token)
        issuer.feed(*token)
    statements.end(issues)
    return [b.statement()._replace(issuer=issuer.name) for b in statements.blocks if b.rows]


def read_ofx(data: bytes) -> list[list[str]]:
    return [list(GRID_HEADER), *(row for s in read_statements(data) for row in s.grid[1:])]
