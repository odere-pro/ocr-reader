# pii-scan: synthetic
"""Bank files with unreadable, ambiguous or repeated entries: none vanishes or is guessed, the file needs review."""

from __future__ import annotations

from decimal import Decimal

import pytest

from adapters.readers import FileReader, camt053, mt940, ofx
from domain.errors import FileTooLarge
from domain.values import parse_amount

from .test_bank_file_report import _closing_gate, _parse
from .test_bank_file_statements import IBAN_A, MT_ONE, MT_TWO, ONE, TWO, _camt, _gate, _mt, _ofx
from .test_camt053 import _bal, _ntry
from .test_camt053 import _doc as camt_doc
from .test_ofx import build_sgml

GOOD_TXN = "<STMTTRN><DTPOSTED>20260901<TRNAMT>-5.00<FITID>G<NAME>GOOD</STMTTRN>"


def _ends_ok(name: str, data: bytes) -> bool:
    return _parse(name, data).metadata.status == "ok"


def _needs_review(name: str, data: bytes):
    """The parsed result; whatever is wrong, the file never ends ``ok``."""
    result = _parse(name, data)
    assert result.metadata.status in {"needs_review", "failed"}, result.metadata.quality.gates
    return result


def _failed(result) -> set[str]:
    return {g.name for g in result.metadata.quality.gates if not g.passed}


def _ofx_txns(*txns: str) -> bytes:
    return (
        "OFXHEADER:100\n\n<OFX><STMTRS><CURDEF>SEK<BANKACCTFROM><ACCTID>1</BANKACCTFROM><BANKTRANLIST>"
        f"{''.join(txns)}</BANKTRANLIST></STMTRS></OFX>"
    ).encode()


def _ofx_txn(amount: str, posted: str = "20260902", extra: str = "") -> str:
    return f"<STMTTRN><DTPOSTED>{posted}<TRNAMT>{amount}<FITID>X{amount}<NAME>BAD{extra}</STMTTRN>"


# ------------------------------------------------------------------ MT940


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize(
    "entry",
    ["240102D12.34NTRF", "240102D1.234,56NTRF", "240102D1,234,56NTRF", "240102D1 234,56NTRF", "240102D12'345,00NTRF",
     "241302D12,34NTRF", "2401020230D12,34NTRF", "240102X12,34NTRF", "240102D" + "9" * 40 + "NTRF", "240102DNTRF"],
)  # fmt: skip
def test_mt940_unreadable_entry_is_a_parse_error(entry: str) -> None:
    data = f":20:A\n:25:ACC\n:61:240101C5,00NTRF\n:86:GOOD\n:61:{entry}\n:86:BAD\n".encode()
    result = _needs_review("a.sta", data)
    assert [t.amount for t in result.report.transactions] == [5]
    assert "no_parse_errors" in _failed(result)


@pytest.mark.req("REQ-03")
def test_mt940_only_unreadable_entries_never_end_ok() -> None:
    assert not _ends_ok("a.sta", b":20:A\n:25:ACC\n:60F:C240101EUR1,00\n:61:240102D12.34NTRF\n:62F:C240102EUR1,00\n")


@pytest.mark.req("REQ-03")
def test_mt940_message_that_is_cut_off_needs_review() -> None:
    assert "page_checks" in _failed(_needs_review("a.sta", MT_ONE.partition(":62F:")[0].encode()))
    for tag in (":25:", ":60F:", ":61:", ":62F:"):
        assert "page_checks" in _failed(_needs_review("a.sta", (MT_ONE + MT_TWO.partition(tag)[0]).encode()))


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize("tag", ["60F", "62F", "62M"])
@pytest.mark.parametrize("value", ["C240105EUR99.00", "C240105EUR", "X240105EUR99,00", "C240105EUR9.999,00"])
def test_mt940_unreadable_balance_needs_review(tag: str, value: str) -> None:
    data = f":20:A\n:25:ACC\n:61:240102D12,00NTRF\n:{tag}:{value}\n".encode()
    assert "page_checks" in _failed(_needs_review("a.sta", data))


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize(
    "block",
    [
        ":20:A\n:25:ACC\n:60F:C240101EUR10,00\n:61:240102D5,00NTRF\n:62F:C240102USD5,00\n",  # closing currency
        MT_ONE.replace(":20:A", ":20:A\n:25:OTHER"),  # two accounts in one message
        MT_ONE + MT_TWO.replace(":20:B\n", "").replace("D240102EUR15,00\n:61", "D240102EUR99,00\n:61"),  # gap, no :20:
        MT_ONE + ":62F:D240102EUR16,00\n",  # two closings
        MT_ONE.replace(":86:A", ":86:A\n :61 :240102D7,00NTRF"),  # a broken tag
        ":20:A\n:25:ACC\n:60F:C240101EUR10,00\n:62F:C240102EUR5,00\n" + MT_ONE,  # balance moves without entries
    ],
)
def test_mt940_ambiguous_message_needs_review(block: str) -> None:
    assert not _ends_ok("a.sta", block.encode())


@pytest.mark.req("REQ-03")
def test_mt940_entries_are_found_whatever_wraps_them() -> None:
    """Leading blanks, CR line ends, a tag on the {4: line, a trailer on the last line, entries before :20:."""
    plain = [r for t in mt940.read_mt940((MT_ONE + MT_TWO).encode()).tables for r in t.rows]
    for text in (
        (MT_ONE + MT_TWO).replace(":61:", "  :61:"),
        (MT_ONE + MT_TWO).replace("\n", "\r"),
        MT_ONE + (MT_TWO.replace(":20:B", "{1:F01}{4::20:B").rstrip("\n") + "-}{5:{MAC:1}}\n"),
    ):
        assert [r for t in mt940.read_mt940(text.encode()).tables for r in t.rows] == plain
    early = mt940.read_mt940(b":61:240101C5,00NTRF\n:20:A\n:25:ACC\n:61:240102C6,00NTRF\n")
    assert [r[3] for t in early.tables for r in t.rows] == ["5.00", "6.00"]


# ------------------------------------------------------------------ OFX


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize(
    "txn",
    [_ofx_txn(a) for a in ("-1,234.56", "(10.00)", "10.00-", "", "abc", "1E5", "NaN", "Infinity", "1_000", "1,234",
                           "1.234,56", "1 000.00", "1<234.56", "--5", "9" * 40)]
    + [_ofx_txn("-5.00", d) for d in ("0", "", "00000000", "2026-09", "20260231", "202609021")]
    + ["<STMTTRN><TRNAMT>-7.00<NAME>NO DATE</STMTTRN>", "<STMTTRN><DTPOSTED>20260902<NAME>NO AMOUNT</STMTTRN>",
       _ofx_txn("-5.00", extra="<DTPOSTED>20260903<TRNAMT>-6.00"), _ofx_txn("-5.00", extra="<CORRECTFITID>G"),
       "<STMTTRN/>", _ofx_txn("-5.00").replace("<STMTTRN>", "<STMTRN>")],
)  # fmt: skip
def test_ofx_unreadable_entry_is_a_parse_error(txn: str) -> None:
    result = _needs_review("a.ofx", _ofx_txns(GOOD_TXN, txn, GOOD_TXN.replace("<FITID>G", "<FITID>H")))
    assert [t.amount for t in result.report.transactions] == [-5, -5]
    assert _failed(result) == {"no_parse_errors"}


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize("bad", [_ofx_txn("(10.00)"), _ofx_txn("-5.00", "0")])
def test_a_statement_of_only_unreadable_entries_is_not_dropped(bad: str) -> None:
    good = _ofx_txns(GOOD_TXN, GOOD_TXN.replace("<FITID>G", "<FITID>H"))
    data = good.replace(b"</OFX>", _ofx_txns(*[bad] * 6).partition(b"<OFX>")[2])
    assert "no_parse_errors" in _failed(_needs_review("a.ofx", data))
    assert "no_parse_errors" in _failed(_needs_review("a.ofx", _ofx_txns(*[bad] * 6, *[GOOD_TXN] * 2)))


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize(
    ("amount", "shown"),
    [("-12.5", "-12.5"), ("+3", "3"), ("12,50", "12.50"), (".5", "0.5"), ("-1234.", "-1234"), ("1.234", "1.2340")],
)
def test_ofx_plain_amounts_still_read(amount: str, shown: str) -> None:
    assert ofx.read_ofx(_ofx_txns(_ofx_txn(amount)))[1][3] == shown


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize("cut", ["<NAME>GOOD</STMTTRN></BANK", "</BANKTRANLIST>", "</OFX>"])
def test_ofx_file_that_is_cut_off_needs_review(cut: str) -> None:
    data = _ofx_txns(GOOD_TXN, _ofx_txn("-6.00"), GOOD_TXN.replace("01<TRNAMT>", "03<TRNAMT>"))
    assert _parse("a.ofx", data).metadata.status == "ok"
    head = data.decode()
    assert cut in head
    assert "no_parse_errors" in _failed(_needs_review("a.ofx", head[: head.rindex(cut)].encode()))


@pytest.mark.req("REQ-03")
def test_ofx_tags_with_attributes_are_read() -> None:
    data = _ofx_txns(GOOD_TXN.replace("<STMTTRN>", '<STMTTRN id="1">'))
    assert len(ofx.read_ofx(data)) == 2


@pytest.mark.req("REQ-03")
def test_ofx_huge_exponent_is_refused_without_memory() -> None:
    result = _needs_review("a.ofx", _ofx_txns(GOOD_TXN, _ofx_txn("1E999999999999"), _ofx_txn("1E-999999999999")))
    assert result.metadata.quality.parse_errors == 2


@pytest.mark.req("REQ-03")
def test_ofx_more_entries_than_the_limit_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ofx, "MAX_TXNS", 2)
    with pytest.raises(FileTooLarge):
        FileReader().read(_ofx_txns(*[GOOD_TXN] * 3), "a.ofx")
    assert len(ofx.read_ofx(_ofx_txns(*[GOOD_TXN] * 2))) == 3


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize(
    ("aggregate", "currency"),
    [
        ("<ORIGCURRENCY><CURRATE>1.1<CURSYM>USD</ORIGCURRENCY>", "SEK"),
        ("<ORIGCURRENCY><CURRATE>1.1<CURSYM>USD", "SEK"),
        ("<CURSYM>USD", "SEK"),
        ("<CURRENCY><CURRATE>1.1<CURSYM>EUR</CURRENCY>", "EUR"),
        ("<ORIGCURRENCY><CURSYM>USD</ORIGCURRENCY><CURRENCY><CURSYM>EUR</CURRENCY>", "EUR"),
    ],
)
def test_ofx_only_the_currency_aggregate_sets_the_currency(aggregate: str, currency: str) -> None:
    assert ofx.read_ofx(_ofx_txns(_ofx_txn("-1.00", extra=aggregate)))[1][4] == currency


# ------------------------------------------------------------------ CAMT.053

ENTRY = _ntry("10.00", "CRDT", "2024-03-01", "2024-03-01", "Good")
ACCT = f"<Acct><Id><IBAN>{IBAN_A}</IBAN></Id></Acct>"


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize(
    ("old", "new"),
    [(">10.00<", f">{a}<") for a in ("", " ", "1E5", "1,234.56", "-10.00", "ten", "1 000.00", "9" * 40)]
    + [("<CdtDbtInd>CRDT</CdtDbtInd>", x) for x in ("", "<CdtDbtInd/>", "<CdtDbtInd>C</CdtDbtInd>")]
    + [("<Sts>BOOK</Sts>", "<Sts>XXXX</Sts>")]
    + [("<BookgDt><Dt>2024-03-01</Dt></BookgDt>", x) for x in ("", "<BookgDt/>", "<BookgDt><Dt>1/3/24</Dt></BookgDt>")]
    + [('<Amt Ccy="SEK">10.00</Amt>', "")],
)
def test_camt_unreadable_entry_is_a_parse_error(old: str, new: str) -> None:
    assert old in ENTRY
    result = _needs_review("a.xml", camt_doc(ACCT + ENTRY + ENTRY.replace(old, new) + ENTRY))
    assert len(result.report.transactions) == 2
    assert _failed(result) == {"no_parse_errors"}


@pytest.mark.req("REQ-03")
def test_camt_statement_of_only_unreadable_entries_is_not_dropped() -> None:
    bad = ENTRY.replace("<CdtDbtInd>CRDT</CdtDbtInd>", "") * 6
    assert "no_parse_errors" in _failed(_needs_review("a.xml", camt_doc(ACCT + ENTRY, ACCT + bad)))
    assert "no_parse_errors" in _failed(_needs_review("a.xml", camt_doc(ACCT + bad + ENTRY * 2)))


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize("status", ["PDNG", "INFO", "FUTR"])
@pytest.mark.parametrize("form", ["<Sts>{}</Sts>", "<Sts><Cd>{}</Cd></Sts>"])
def test_camt_entry_that_is_not_booked_does_not_count(status: str, form: str) -> None:
    pending = ENTRY.replace("<Sts>BOOK</Sts>", form.format(status)).replace("10.00", "77.00")
    booked = ENTRY.replace("<Sts>BOOK</Sts>", form.format("BOOK"))
    body = ACCT + _bal("OPBD", "0.00", "CRDT") + booked + pending + _bal("CLBD", "10.00", "CRDT")
    result = _parse("a.xml", camt_doc(body, ACCT + pending))
    assert [t.amount for t in result.report.transactions] == [10]
    assert result.metadata.status == "ok", result.metadata.quality.gates
    assert [w for w in result.metadata.quality.warnings if f"1 entry not booked ({status})" in w]
    assert len(result.metadata.quality.warnings) == 2
    _needs_review("a.xml", camt_doc(ACCT + pending))  # nothing is booked


@pytest.mark.req("REQ-03")
def test_camt_entry_without_a_status_is_booked() -> None:
    assert len(camt053.read_camt053(camt_doc(ENTRY.replace("<Sts>BOOK</Sts>", "")))) == 2


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize("code", ["OPBD", "CLBD"])
@pytest.mark.parametrize(("old", "new"), [(">7.00<", "><"), (">7.00<", ">7,00<"), ("<CdtDbtInd>CRDT</CdtDbtInd>", "")])
def test_camt_unreadable_balance_needs_review(code: str, old: str, new: str) -> None:
    body = ACCT + ENTRY + _bal(code, "7.00", "CRDT").replace(old, new)
    assert "no_parse_errors" in _failed(_needs_review("a.xml", camt_doc(body)))


@pytest.mark.req("REQ-03")
def test_camt_two_different_closing_balances_need_review() -> None:
    body = ACCT + _bal("OPBD", "0.00", "CRDT") + ENTRY + _bal("CLBD", "10.00", "CRDT") + _bal("CLBD", "11.00", "CRDT")
    assert not _ends_ok("a.xml", camt_doc(body))


@pytest.mark.req("REQ-03")
def test_camt_balance_that_moves_without_entries_needs_review() -> None:
    empty = ACCT + _bal("OPBD", "130.00", "CRDT") + _bal("CLBD", "500.00", "CRDT")
    _needs_review("a.xml", camt_doc(ONE, empty))
    still = empty.replace("500.00", "130.00")
    assert _parse("a.xml", camt_doc(ONE, still, TWO)).metadata.status == "ok"


# ------------------------------------------------------------------ joining statements


def _one(opening: str, amount: str, ind: str, day: int, closing: str) -> str:
    return _camt(opening, [(amount, ind, f"2024-01-{day:02}")], closing)


OUT, BACK = _one("100.00", "50.00", "DBIT", 3, "50.00"), _one("50.00", "50.00", "CRDT", 2, "100.00")


@pytest.mark.req("REQ-03")
def test_statements_that_chain_both_ways_join_by_date() -> None:
    result = _parse("a.xml", camt_doc(OUT, BACK))  # newest first
    assert (result.report.opening_balance, result.report.closing_balance) == (50, 50)
    assert [t.amount for t in result.report.transactions] == [50, -50]
    oldest_first = _parse("a.xml", camt_doc(BACK, OUT))
    assert oldest_first.report.transactions == [
        t.model_copy(update={"source_page": s.source_page, "source_row": s.source_row})
        for t, s in zip(result.report.transactions, oldest_first.report.transactions, strict=True)
    ]
    assert result.metadata.status == oldest_first.metadata.status == "ok"


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize("order", [1, -1])
def test_statements_that_chain_both_ways_on_one_day_are_not_joined(order: int) -> None:
    pair = [OUT, BACK.replace("2024-01-02", "2024-01-03")]
    assert not _ends_ok("a.xml", camt_doc(*pair[::order]))


@pytest.mark.req("REQ-03")
def test_a_chain_against_the_dates_is_not_joined() -> None:
    assert not _ends_ok("a.xml", camt_doc(OUT, _one("50.00", "30.00", "CRDT", 2, "80.00")))


@pytest.mark.req("REQ-03")
def test_a_gap_hidden_by_a_statement_that_nets_to_zero_needs_review() -> None:
    flat = _camt("100.00", [("5.00", "CRDT", "2024-01-01"), ("5.00", "DBIT", "2024-01-01")], "100.00")
    result = _needs_review("a.xml", camt_doc(flat, _one("500.00", "50.00", "CRDT", 2, "550.00")))
    assert _closing_gate(result).passed  # the sums do not tell
    assert _failed(result) == {"statements_distinct", "printed_balances"}


# ------------------------------------------------------------------ gates over several statements


@pytest.mark.req("REQ-03")
def test_known_and_unknown_account_in_one_file_need_review() -> None:
    flat = _camt("100.00", [("5.00", "CRDT", "2024-01-01"), ("5.00", "DBIT", "2024-01-01")], "100.00", iban=None)
    for pair in ((flat, ONE), (ONE, flat)):
        gate = _gate(_needs_review("a.xml", camt_doc(*pair)))
        assert gate is not None
        assert "unknown account" in gate.detail
        assert IBAN_A not in gate.detail
    _needs_review("a.ofx", _ofx(("STMTRS", "", "SEK", "-1.00"), ("STMTRS", "", "SEK", "2.00")))


FLAT = [("5.00", "CRDT", "2024-01-01"), ("5.00", "DBIT", "2024-01-01")]


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("a.xml", camt_doc(*[_camt("100.00", FLAT, "100.00")] * 2)),
        ("a.xml", camt_doc(*[ACCT + ENTRY] * 2)),  # no balances
        ("a.ofx", _ofx(("STMTRS", "1", "SEK", "-1.00")).replace(b"</OFX>", b"") * 2),
        ("a.ofx", _ofx_txns(GOOD_TXN, _ofx_txn("-6.00")) + _ofx_txns(GOOD_TXN, _ofx_txn("-7.00")).split(b"<OFX>")[1]),
        ("a.sta", b":20:A\n:25:ACC\n:61:240102D5,00NTRF\n:86:X\n" * 2),
    ],
)
def test_repeated_statements_need_review(name: str, data: bytes) -> None:
    result = _needs_review(name, data)
    assert "statements_distinct" in _failed(result)


@pytest.mark.req("REQ-03")
def test_equal_entries_the_balances_count_twice_are_valid() -> None:
    fee = [
        _mt(r, "ACC", f"C240102{o},00", "240102D10,00", f"C240102{c},00") for r, o, c in (("A", 100, 90), ("A", 90, 80))
    ]
    assert _parse("a.sta", "".join(fee).encode()).metadata.status == "ok"


@pytest.mark.req("REQ-03")
def test_rows_in_two_currencies_need_review() -> None:
    body = ACCT + ENTRY + ENTRY.replace("SEK", "EUR")
    gate = _gate(_needs_review("a.xml", camt_doc(body)))
    assert gate is not None
    assert "2 currencies" in gate.detail
    _needs_review("a.ofx", build_sgml().replace(b"<TRNAMT>-109.00", b"<CURRENCY><CURSYM>EUR</CURRENCY><TRNAMT>-109.00"))


@pytest.mark.req("REQ-03")
def test_plain_files_get_no_statement_gates() -> None:
    csv = b"Date,Description,Amount,Currency\n2024-01-01,A,-1.00,SEK\n2024-01-02,B,-2.00,EUR\n"
    result = _parse("a.csv", csv)
    assert {g.name for g in result.metadata.quality.gates} & {"multi_account", "statements_distinct"} == set()


@pytest.mark.req("REQ-03")
def test_an_amount_too_long_to_add_exactly_is_refused() -> None:
    assert parse_amount("9" * 22 + ".99") == Decimal("9" * 22 + ".99")
    assert parse_amount("9" * 25) is None
    assert parse_amount("1," + ",".join(["000"] * 9)) is None
