# pii-scan: synthetic
"""Bank files with several statements: accounts are never mixed, one account's continuous statements join up."""

from __future__ import annotations

import pytest

from adapters.readers import FileReader, ofx
from domain.document import DocPage
from domain.gates import READING_GATES, multi_account_gates

from .test_bank_file_report import _closing_gate, _parse
from .test_camt053 import _bal, _ntry
from .test_camt053 import _doc as camt_doc

IBAN_A, IBAN_B = "SE4550000000058398257466", "SE3550000000054910000003"


def _camt(
    opening: str, amounts: list[tuple[str, str, str]], closing: str, *, iban: str | None = IBAN_A, ccy: str = "SEK"
) -> str:
    """One statement body; ``amounts`` are (amount, CRDT/DBIT, date)."""
    acct = f"<Acct><Id><IBAN>{iban}</IBAN></Id></Acct>" if iban else ""
    body = "".join(_ntry(a, cd, day, day, f"T{a}") for a, cd, day in amounts)
    return (acct + _bal("OPBD", opening, "CRDT") + body + _bal("CLBD", closing, "CRDT")).replace("SEK", ccy)


ONE = _camt("100.00", [("50.00", "CRDT", "2024-03-01"), ("20.00", "DBIT", "2024-03-02")], "130.00")
TWO = _camt("130.00", [("30.00", "DBIT", "2024-03-03"), ("5.00", "CRDT", "2024-03-04")], "105.00")


def _mt(ref: str, account: str, opening: str, entry: str, closing: str, ccy: str = "EUR") -> str:
    """``opening`` / ``closing`` as C/D + yymmdd + amount."""
    bal = [f"{b[:7]}{ccy}{b[7:]}" for b in (opening, closing)]
    return f":20:{ref}\n:25:{account}\n:60F:{bal[0]}\n:61:{entry}NTRF\n:86:{ref}\n:62F:{bal[1]}\n"


MT_ONE = _mt("A", "ACC", "D24010110,00", "240102D5,00", "D24010215,00")
MT_TWO = _mt("B", "ACC", "D24010215,00", "240103C20,00", "C2401035,00")


def _ofx(*blocks: tuple[str, str, str, str]) -> bytes:
    """(statement tag, account, currency, amount) per block; SGML with unclosed leaves."""
    out = ["OFXHEADER:100\nDATA:OFXSGML\n\n<OFX>"]
    for i, (tag, account, currency, amount) in enumerate(blocks, start=1):
        cur = f"<CURDEF>{currency}\n" if currency else ""
        acct = f"<BANKACCTFROM><BANKID>1\n<ACCTID>{account}\n</BANKACCTFROM>" if account else ""
        out.append(
            f"<{tag}>{cur}{acct}<BANKTRANLIST><STMTTRN><DTPOSTED>2026090{i}<TRNAMT>{amount}<FITID>T{i}<NAME>N{i}\n"
            f"<BANKACCTTO><ACCTID>777\n</BANKACCTTO></STMTTRN></BANKTRANLIST><LEDGERBAL><BALAMT>1.00\n</LEDGERBAL></{tag}>"
        )
    return "\n".join([*out, "</OFX>"]).encode()


def _gate(result, name: str = "multi_account"):
    return next((g for g in result.metadata.quality.gates if g.name == name), None)


@pytest.mark.req("REQ-10")
@pytest.mark.parametrize(
    ("name", "data", "secrets"),
    [
        (
            "two.xml",
            camt_doc(ONE, TWO.replace(IBAN_A, IBAN_B)),
            [IBAN_A, IBAN_B],
        ),
        ("two.sta", (MT_ONE.replace("ACC", "1111222") + MT_TWO.replace("ACC", "3333444")).encode(), ["1111222"]),
        ("two.ofx", _ofx(("STMTRS", "1111222", "SEK", "-1.00"), ("STMTRS", "3333444", "SEK", "2.00")), ["1111222"]),
        ("card.ofx", _ofx(("STMTRS", "1111222", "SEK", "-1.00"), ("CCSTMTRS", "3333", "SEK", "2.00")), ["1111222"]),
    ],
)
def test_two_named_accounts_in_one_file_are_split(name: str, data: bytes, secrets: list[str]) -> None:
    result = _parse(name, data)
    assert result.metadata.status == "ok", result.metadata.quality.gates
    assert _gate(result) is None
    assert [a.rows for a in result.report.accounts] == [
        sum(t.account_index == i for t in result.report.transactions) for i in range(2)
    ]
    assert not any(s in result.metadata.model_dump_json() for s in secrets)


@pytest.mark.req("REQ-10")
@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("two.xml", camt_doc(ONE, TWO.replace("SEK", "EUR"))),
        ("two.sta", (MT_ONE + MT_TWO.replace("EUR", "USD")).encode()),
        ("two.ofx", _ofx(("STMTRS", "1", "SEK", "-1.00"), ("STMTRS", "1", "EUR", "2.00"))),
    ],
)
def test_two_currencies_of_one_account_are_split(name: str, data: bytes) -> None:
    result = _parse(name, data)
    assert result.metadata.status == "ok", result.metadata.quality.gates
    assert len({a.currency for a in result.report.accounts}) == 2
    assert [a.currency for a in result.report.accounts] == [a.account.currency for a in result.report.accounts]
    assert (result.report.currency, result.report.account.currency) == (None, None)


@pytest.mark.req("REQ-11")
@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("same.xml", camt_doc(ONE, TWO)),
        ("spaced.xml", camt_doc(ONE, TWO.replace(IBAN_A, "se45 5000 0000 0583 9825 7466"))),
        ("same.sta", (MT_ONE + MT_TWO).encode()),
        ("same.ofx", _ofx(("STMTRS", "1", "SEK", "-1.00"), ("STMTRS", "1", "SEK", "2.00"))),
    ],
)
def test_one_known_account_adds_no_gate(name: str, data: bytes) -> None:
    assert _gate(_parse(name, data)) is None


@pytest.mark.req("REQ-11")
@pytest.mark.parametrize(
    ("name", "data", "opening", "closing"),
    [
        ("asc.xml", camt_doc(ONE, TWO), 100, 105),
        ("newest-first.xml", camt_doc(TWO, ONE), 100, 105),
        ("asc.sta", (MT_ONE + MT_TWO).encode(), -10, 5),
        ("newest-first.sta", (MT_TWO + MT_ONE).encode(), -10, 5),
    ],
)
def test_continuous_statements_of_one_account_verify(name: str, data: bytes, opening: int, closing: int) -> None:
    result = _parse(name, data)
    assert result.metadata.status == "ok", result.metadata.quality.gates
    assert (result.report.opening_balance, result.report.closing_balance) == (opening, closing)
    assert _closing_gate(result).applicable
    assert _closing_gate(result).passed
    days = [t.booking_date for t in result.report.transactions]
    assert days == sorted(days)


@pytest.mark.req("REQ-11")
def test_rows_newest_first_in_every_statement_verify() -> None:
    late = _camt("130.00", [("5.00", "CRDT", "2024-03-04"), ("30.00", "DBIT", "2024-03-03")], "105.00")
    early = _camt("100.00", [("20.00", "DBIT", "2024-03-02"), ("50.00", "CRDT", "2024-03-01")], "130.00")
    result = _parse("desc.xml", camt_doc(late, early))
    assert result.metadata.status == "ok", result.metadata.quality.gates
    assert [t.booking_date.day for t in result.report.transactions] == [1, 2, 3, 4]


@pytest.mark.req("REQ-11")
@pytest.mark.parametrize("order", [1, -1])
def test_gap_between_statements_still_fails(order: int) -> None:
    gap = TWO.replace("130.00", "131.00").replace("105.00", "106.00")
    result = _parse("gap.xml", camt_doc(*[ONE, gap][::order]))
    assert not _closing_gate(result).passed
    assert result.metadata.status == "needs_review"


@pytest.mark.req("REQ-11")
def test_errors_that_cancel_out_across_statements_still_fail() -> None:
    """Continuous balances, but each statement misses its own closing by the opposite amount."""
    one = ONE.replace('<Amt Ccy="SEK">50.00', '<Amt Ccy="SEK">55.00')
    two = TWO.replace('<Amt Ccy="SEK">30.00', '<Amt Ccy="SEK">35.00')
    result = _parse("cancel.xml", camt_doc(one, two))
    assert not _closing_gate(result).passed


@pytest.mark.req("REQ-10")
def test_statements_without_a_known_account_are_not_joined() -> None:
    result = _parse("unknown.xml", camt_doc(*(s.replace(IBAN_A, "") for s in (ONE, TWO))))
    assert not _closing_gate(result).passed


@pytest.mark.req("REQ-10")
def test_joined_rows_keep_their_source_numbers() -> None:
    document = FileReader().read((MT_ONE + MT_TWO).encode(), "a.sta").document
    assert [[(r[2], t.row_number(i)) for i, r in enumerate(t.rows)] for t in document.tables] == [
        [("Opening balance", 1), ("A", 2)],
        [("B", 2), ("Closing balance", 3)],
    ]
    newest_first = FileReader().read((MT_TWO + MT_ONE).encode(), "a.sta").document
    assert [p.number for p in newest_first.pages] == [2, 1]


@pytest.mark.req("REQ-10")
def test_pages_carry_account_and_currency() -> None:
    reader = FileReader()
    pages = reader.read(camt_doc(ONE), "a.xml").document.pages
    assert [(p.account, p.currency) for p in pages] == [(IBAN_A, "SEK")]
    pages = reader.read(camt_doc(ONE.replace(f"<IBAN>{IBAN_A}</IBAN>", "<Othr><Id>55</Id></Othr>")), "a.xml")
    assert pages.document.pages[0].account == "55"
    pages = reader.read(MT_ONE.encode(), "a.sta").document.pages
    assert [(p.account, p.currency) for p in pages] == [("ACC", "EUR")]
    data = _ofx(("STMTRS", "1", "SEK", "-1.00"), ("CCSTMTRS", "2", "eur", "2.00"))
    pages = reader.read(data, "a.ofx").document.pages
    assert [p.currency for p in pages] == ["SEK", "EUR"]
    assert len({p.account for p in pages}) == 2


@pytest.mark.req("REQ-03")
def test_ofx_currency_does_not_leak_into_the_next_statement() -> None:
    rows = ofx.read_ofx(_ofx(("STMTRS", "1", "SEK", "-1.00"), ("STMTRS", "1", "", "2.00")))[1:]
    assert [r[4] for r in rows] == ["SEK", ""]


@pytest.mark.req("REQ-11")
def test_ofx_ledger_balance_is_never_a_verified_closing() -> None:
    """LEDGERBAL is the balance at download time with no opening beside it: it proves nothing about the rows."""
    result = _parse("a.ofx", _ofx(("STMTRS", "1", "SEK", "-1.00")))
    assert result.report.closing_balance is None
    assert not _closing_gate(result).applicable


@pytest.mark.req("REQ-03")
def test_only_statements_with_rows_or_the_header_page_count() -> None:
    """Statement B has no rows, and a PDF names nothing."""
    a, b = DocPage(1, "text", account="A"), DocPage(2, "text", account="B")
    assert multi_account_gates([a, b]) == []
    assert multi_account_gates([DocPage(1, "sheet"), b]) == []
    assert multi_account_gates([DocPage(1, "text"), DocPage(2, "text")]) == []
    assert "multi_account" in READING_GATES
