# pii-scan: synthetic
"""Schema 2.0 and later: the fields a host app needs for its own permanent ids, pending and drift checks."""

from __future__ import annotations

import hashlib
from decimal import Decimal
from pathlib import Path

import pytest

from adapters.banks.toml_registry import TomlBankRegistry
from adapters.store.memory import MemoryArtifactStore
from application.ports import ParseOptions, ParseRequest
from application.runs import idempotency_key
from domain import report as report_module
from domain.export import standard_csv
from domain.report import CSV_COLUMNS, StatementReport
from domain.values import currency_code
from wiring import ReaderConfig, build_service

HANDELSBANKEN = (
    "Kontonummer;600012345678\n\nReskontradatum;Transaktionsdatum;Text;Belopp;Saldo\n"
    ";2026-03-21;Prel KORTKOP;-99,00;\n"
    "2026-03-20;2026-03-19;COOP  KONSUM;-245,10;8120,30\n"
    "2026-03-15;2026-03-15;ICA NARA TESTBY;-50,00;8365,40\n"
    "2026-03-02;2026-03-01;Swish Test Person;1200,00;8415,40\n"
).encode("latin-1")
SEB_SWEDISH = (
    "Bokföringsdatum;Valutadatum;Verifikationsnummer;Text/mottagare;Belopp;Saldo\n"
    "2026-01-15;2026-01-15;5501234567;ICA SUPERMARKET;-387,45;15 432,50\n"
    "2026-01-10;2026-01-10;5501234565;Lön;32 000,00;15 819,95\n"
).encode()
SEB_ENGLISH = (
    "﻿Booking date;Value date;Voucher number;Text;Amount;Balance\n"
    "2026-03-20;2026-03-20;5490110;KAFE TESTHORNAN;-45.000;1910.000\n"
    "2026-03-15;2026-03-15;5490109;ICA NARA TESTBY;-50.125;1955.000\n"
).encode()
SEB_PLAIN = (
    b"Datum;Valuta;Text;Belopp;Saldo\n"
    b"2026-03-20;2026-03-20;KAFE TESTHORNAN;-45,00;1910,00\n"
    b"2026-03-15;2026-03-14;ICA NARA TESTBY;-50,00;1955,00\n"
)
MT940 = (
    b":20:A\n:25:SE111\n:28C:1\n:60F:C260101SEK100,00\n"
    b":61:2601020102D10,00NTRFCUSTREF1//BANKREF1\n:86:ONE\n"
    b":61:2601030103D5,00NMSCNONREF\n:86:TWO\n:62F:C260103SEK85,00\n"
)
CAMT = (
    b'<?xml version="1.0"?><Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.02"><BkToCstmrStmt><Stmt>'
    b"<Id>1</Id><Acct><Id><IBAN>SE3550000000054910000003</IBAN></Id></Acct>"
    b'<Ntry><NtryRef>R1</NtryRef><Amt Ccy="SEK">10.00</Amt><CdtDbtInd>DBIT</CdtDbtInd><Sts>BOOK</Sts>'
    b"<BookgDt><Dt>2026-01-02</Dt></BookgDt><AcctSvcrRef>SVC1</AcctSvcrRef><AddtlNtryInf>ONE</AddtlNtryInf></Ntry>"
    b'<Ntry><NtryRef>R2</NtryRef><Amt Ccy="SEK">20.00</Amt><CdtDbtInd>DBIT</CdtDbtInd><Sts>PDNG</Sts>'
    b"<BookgDt><Dt>2026-01-03</Dt></BookgDt><AddtlNtryInf>PEND</AddtlNtryInf></Ntry>"
    b"</Stmt></BkToCstmrStmt></Document>"
)
OFX = (
    b"OFXHEADER:100\n<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><CURDEF>SEK<BANKTRANLIST><STMTTRN><TRNTYPE>DEBIT"
    b"<DTPOSTED>20260102<TRNAMT>-10.00<FITID>FIT1<CHECKNUM>77<NAME>ONE</STMTTRN></BANKTRANLIST></STMTRS>"
    b"</STMTTRNRS></BANKMSGSRSV1></OFX>"
)


class _Silent:
    def emit(self, event: str, **fields: object) -> None:
        pass


def _parse(data: bytes, name: str, tmp_path: Path):
    config = ReaderConfig(record_runs=False, out_dir=tmp_path, recipes_dir=tmp_path / "recipes", learn_recipes=False)
    with build_service(config, store=MemoryArtifactStore(), events=_Silent()) as service:
        return service.parse(ParseRequest(data=data, filename=name, options=ParseOptions(use_agents=False)))


@pytest.mark.req("REQ-12")
@pytest.mark.parametrize(
    ("data", "name", "references"),
    [
        (SEB_SWEDISH, "s.csv", ["5501234565", "5501234567"]),
        (SEB_ENGLISH, "e.csv", ["5490109", "5490110"]),
        (MT940, "m.sta", ["BANKREF1", None]),
        (CAMT, "c.xml", ["SVC1"]),
        (OFX, "o.ofx", ["FIT1"]),
    ],
    ids=["seb_swedish", "seb_english", "mt940", "camt053", "ofx"],
)
def test_bank_reference_holds_the_banks_own_entry_id(data: bytes, name: str, references: list, tmp_path: Path):
    rows = _parse(data, name, tmp_path).report.transactions

    assert [t.bank_reference for t in rows] == references
    assert all(not {"Verifikationsnummer", "Voucher number"} & set(t.extra) for t in rows)


@pytest.mark.req("REQ-12")
def test_mt940_customer_reference_is_the_reference(tmp_path: Path):
    """NONREF means "no reference"."""
    rows = _parse(MT940, "m.sta", tmp_path).report.transactions

    assert [t.reference for t in rows] == ["CUSTREF1", None]


@pytest.mark.req("REQ-12")
def test_description_raw_keeps_inner_spaces_and_description_stays_normalised(tmp_path: Path):
    coop = _parse(HANDELSBANKEN, "h.csv", tmp_path).report.transactions[-1]

    assert (coop.description_raw, coop.description) == ("COOP  KONSUM", "COOP KONSUM")


@pytest.mark.req("REQ-08")
def test_every_amount_is_exact_with_two_decimals_or_more(tmp_path: Path):
    rows = _parse(SEB_ENGLISH, "e.csv", tmp_path).report.transactions

    assert [str(t.amount) for t in rows] == ["-50.125", "-45.00"]
    assert [str(t.balance) for t in rows] == ["1955.00", "1910.00"]


@pytest.mark.req("REQ-08")
def test_a_currency_column_of_dates_is_the_value_date(tmp_path: Path):
    result = _parse(SEB_PLAIN, "p.csv", tmp_path)
    rows = result.report.transactions

    assert [t.value_date.isoformat() if t.value_date else None for t in rows] == ["2026-03-14", "2026-03-20"]
    assert {t.currency for t in rows} == {None}


@pytest.mark.req("REQ-13")
def test_a_currency_that_is_no_code_is_a_parse_error(tmp_path: Path):
    data = b"Date;Description;Amount;Currency;Balance\n2026-01-02;ONE;-1.00;12X;9.00\n2026-01-03;TWO;-1.00;SEK;8.00\n"

    result = _parse(data, "x.csv", tmp_path)

    assert result.metadata.status == "needs_review"
    assert result.metadata.quality.parse_errors == 1


@pytest.mark.req("REQ-08")
def test_the_report_refuses_a_currency_that_is_no_code():
    with pytest.raises(ValueError, match="pattern"):
        StatementReport(currency="2026-03-14")


@pytest.mark.req("REQ-12")
@pytest.mark.parametrize(
    ("data", "name", "key"),
    [
        (HANDELSBANKEN, "h.csv", "handelsbanken"),
        (SEB_SWEDISH, "s.csv", "seb"),
        (SEB_ENGLISH, "e.csv", "seb"),
        (CAMT, "c.xml", "seb"),
        (CAMT.replace(b"SE3550000000054910000003", b"DE89370400440532013000"), "c.xml", None),
    ],
    ids=["handelsbanken", "seb_swedish", "seb_english", "camt_iban", "unknown"],
)
def test_bank_key_names_the_bank(data: bytes, name: str, key: str | None, tmp_path: Path):
    """The account IBAN of the CAMT sample has the bank code of SEB."""
    assert _parse(data, name, tmp_path).report.bank.key == key


@pytest.mark.req("REQ-09")
def test_a_header_many_banks_use_names_no_bank(tmp_path: Path):
    report = _parse(SEB_PLAIN, "p.csv", tmp_path).report

    assert (report.bank.name, report.bank.key, report.currency) == (None, None, None)


@pytest.mark.req("REQ-08")
def test_a_compact_date_is_no_account(tmp_path: Path):
    data = b"20260102;1\n" + SEB_SWEDISH

    assert _parse(data, "s.csv", tmp_path).report.account.number is None


@pytest.mark.req("REQ-08")
def test_a_row_dated_by_a_word_is_pending(tmp_path: Path):
    data = HANDELSBANKEN.replace(b";2026-03-21;Prel", b"Reserverat;2026-03-21;Prel")

    report = _parse(data, "h.csv", tmp_path).report

    assert (report.pending_rows, len(report.transactions)) == (1, 3)


@pytest.mark.req("REQ-12")
@pytest.mark.parametrize(("cell", "expected"), [
    ("SEK", ("SEK", True)), ("sek.", ("SEK", True)), ("Kr.", (None, True)), ("", (None, True)),
    ("\u20ac", ("EUR", True)), ("2026-03-14", (None, False)), ("12X", (None, False)),
])  # fmt: skip
def test_currency_code(cell: str, expected: tuple):
    assert currency_code(cell) == expected


@pytest.mark.req("REQ-09")
def test_seb_account_is_the_bare_number_above_the_header(tmp_path: Path):
    data = b"Saldo\n00009990001;15432,50\n" + SEB_SWEDISH

    assert _parse(data, "s.csv", tmp_path).report.account.number == "00009990001"


@pytest.mark.req("REQ-09")
def test_a_bare_number_names_no_account_of_another_bank(tmp_path: Path):
    data = b"00009990001;1\n" + HANDELSBANKEN.replace(b"Kontonummer;600012345678\n\n", b"")

    assert _parse(data, "h.csv", tmp_path).report.account.number is None


@pytest.mark.req("REQ-09")
def test_every_registered_bank_has_its_own_key():
    keys = [r.key for r in TomlBankRegistry().rules()]

    assert all(keys)
    assert len(set(keys)) == len(keys)


@pytest.mark.req("REQ-12")
@pytest.mark.parametrize(
    ("data", "name", "pending"),
    [(HANDELSBANKEN, "h.csv", 1), (CAMT, "c.xml", 1), (SEB_SWEDISH, "s.csv", 0)],
    ids=["handelsbanken", "camt053", "none"],
)
def test_pending_rows_are_counted_and_never_booked(data: bytes, name: str, pending: int, tmp_path: Path):
    report = _parse(data, name, tmp_path).report

    assert report.pending_rows == pending
    assert not any("Prel" in t.description or "PEND" in t.description for t in report.transactions)


@pytest.mark.req("REQ-12")
def test_a_balance_line_is_never_a_pending_row(tmp_path: Path):
    data = HANDELSBANKEN + b";2026-03-01;Ing\xe5ende saldo;7215,40;\n"

    assert _parse(data, "h.csv", tmp_path).report.pending_rows == 1


@pytest.mark.req("REQ-12")
def test_raw_cells_line_up_with_the_source_columns(tmp_path: Path):
    report = _parse(HANDELSBANKEN, "h.csv", tmp_path).report

    assert report.source_columns == ["Reskontradatum", "Transaktionsdatum", "Text", "Belopp", "Saldo"]
    assert report.transactions[-1].raw == ["2026-03-20", "2026-03-19", "COOP  KONSUM", "-245,10", "8120,30"]


@pytest.mark.req("REQ-12")
def test_the_report_names_its_file_type_and_layout(tmp_path: Path):
    result = _parse(HANDELSBANKEN, "h.csv", tmp_path)

    assert result.report.file_type == "csv"
    assert result.report.layout_id == result.metadata.recipe.id
    assert result.report.layout_id


@pytest.mark.req("REQ-12")
def test_bank_reference_is_the_last_csv_column(tmp_path: Path):
    report = _parse(SEB_SWEDISH, "s.csv", tmp_path).report

    assert CSV_COLUMNS[-1] == "bank_reference"
    assert standard_csv(report).splitlines()[1].endswith(",5501234565")


@pytest.mark.req("REQ-12")
def test_the_cache_key_depends_on_the_schema_version(monkeypatch: pytest.MonkeyPatch):
    def key() -> str:
        return idempotency_key(b"x", ParseOptions(), tool_version="1", model="m")

    before = key()
    monkeypatch.setattr("application.runs.SCHEMA_VERSION", "9.9")

    assert key() != before
    assert report_module.SCHEMA_VERSION != "9.9"


@pytest.mark.req("REQ-08")
def test_amounts_in_the_report_are_decimals(tmp_path: Path):
    rows = _parse(HANDELSBANKEN, "h.csv", tmp_path).report.transactions

    assert sum((t.amount for t in rows), Decimal(0)) == Decimal("904.90")


HOST_IDS = {
    "handelsbanken": (HANDELSBANKEN, "Handelsbanken", ["b98134aae282", "9a85579b2ca7", "bd02df17282f"]),
    "seb_swedish": (SEB_SWEDISH, "SEB", ["54545054b35d", "97937a9a7a0e"]),
    "seb_english": (SEB_ENGLISH, "SEB", ["343ece9a7994", "d2433753718c"]),
    "seb_plain": (SEB_PLAIN, "SEB", ["829f365eda15", "da44c58b7376"]),
}
"""
A host app (Budget Buddy) gives these bytes these ids with its own parser. It stores them for good:
never edit a value.
"""


@pytest.mark.req("REQ-12")
@pytest.mark.parametrize("layout", HOST_IDS)
def test_a_host_app_can_rebuild_its_permanent_ids(layout: str, tmp_path: Path):
    data, name, ids = HOST_IDS[layout]

    def host_id(t) -> str:
        day = t.value_date if name == "Handelsbanken" else t.booking_date
        parts = (name, day, t.description_raw, t.amount, t.balance or "", t.bank_reference or "")
        return hashlib.sha1("|".join(map(str, parts)).encode(), usedforsecurity=False).hexdigest()[:12]

    assert [host_id(t) for t in _parse(data, "x.csv", tmp_path).report.transactions] == ids
