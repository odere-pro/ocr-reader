# pii-scan: synthetic
from datetime import date
from decimal import Decimal

import pytest

from domain.document import SourceTable
from domain.mapping import (
    ALIASES,
    ColumnMapping,
    alias_mapping,
    apply_mapping,
    header_signature,
    norm_header,
)
from domain.normalise import normalise
from domain.report import SCHEMA_VERSION, StatementReport, report_json_schema
from domain.values import (
    infer_date_format,
    infer_decimal_mark,
    normalize_text,
    parse_amount,
    split_currency,
)

# ------------------------------------------------------------------ values


@pytest.mark.req("REQ-08")
@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (["2026-09-28", "2026-10-01"], "%Y-%m-%d"),
        (["26-09-28", "26-10-01"], "%y-%m-%d"),
        (["28.09.2026", "01.10.2026"], "%d.%m.%Y"),
        (["09/28/2026", "10/01/2026"], "%m/%d/%Y"),  # 28 > 12 forces month-first
        (["28/09/2026", "01/10/2026"], "%d/%m/%Y"),
        (["28 sep 2026", "1 okt 2026"], "%d %b %Y"),  # Swedish month abbreviations
        (["3 mars 2026", "14 maj 2026"], "%d %B %Y"),
        (["3 marzo 2026", "14 octubre 2026"], "%d %B %Y"),  # Spanish
        (["3 février 2026", "14 août 2026"], "%d %B %Y"),  # French
        (["3 maart 2026", "14 mei 2026"], "%d %B %Y"),  # Dutch
        (["3 marca 2026", "14 października 2026"], "%d %B %Y"),  # Polish
        (["3 березня 2026", "14 жовтня 2026"], "%d %B %Y"),  # Ukrainian
    ],
)
def test_infer_date_format(values, expected):
    assert infer_date_format(values) == expected


@pytest.mark.req("REQ-08")
def test_date_probe_tolerates_leading_non_date_rows():
    values = ["Pending", "Ingående saldo", *["28.09.2026"] * 30]
    assert infer_date_format(values) == "%d.%m.%Y"


@pytest.mark.req("REQ-08")
def test_ambiguous_dates_prefer_small_span_then_day_first():
    # 01/02 .. 03/02: day-first gives 1-3 Feb (span 2 days); month-first gives Jan 2 - Mar 2.
    assert infer_date_format(["01/02/2026", "02/02/2026", "03/02/2026"]) == "%d/%m/%Y"
    assert infer_date_format(["02/01/2026", "02/02/2026"], day_first=False) == "%m/%d/%Y"


@pytest.mark.req("REQ-08")
@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (["-21 304,16", "1 000,00"], ","),
        (["-1,234.50", "99.00"], "."),
        (["1.234,56"], ","),
        (["1,234", "5,678"], "."),  # thousands groups only → decimal is '.'
        (["100", "200"], None),
    ],
)
def test_infer_decimal_mark(values, expected):
    assert infer_decimal_mark(values) == expected


@pytest.mark.req("REQ-08")
@pytest.mark.parametrize(
    ("raw", "decimal", "expected"),
    [
        ("-21 304,16", ",", "-21304.16"),
        ("1 200.00 CR", ".", "1200.00"),
        ("45.00 DR", ".", "-45.00"),
        ("−59,00 kr", ",", "-59.00"),
        ("EUR 1.234,50", ",", "1234.50"),
        ("(12.00)", ".", "-12.00"),
        ("12,00-", ",", "-12.00"),
    ],
)
def test_parse_amount(raw, decimal, expected):
    assert parse_amount(raw, decimal) == Decimal(expected)


@pytest.mark.req("REQ-08")
def test_split_currency_and_text():
    assert split_currency("EUR 12,00") == ("12,00", "EUR")
    assert split_currency("€12.00") == ("12.00", "EUR")
    assert split_currency("12,00 kr")[1] is None
    assert normalize_text("  RÄNTA  TESTLÅN \n 0000 ") == "RÄNTA TESTLÅN 0000"


# ------------------------------------------------------------------ mapping


def _alias(header: list[str]) -> ColumnMapping:
    m = alias_mapping(header)
    assert m is not None
    return m


@pytest.mark.req("REQ-08")
def test_alias_mapping_handelsbanken_with_category_extra():
    m = _alias(["Reskontradatum", "Transaktionsdatum", "Text", "Belopp", "Saldo", "Kategori"])
    assert m.targets == ["booking_date", "value_date", "description", "amount", "balance", "extra"]
    assert m.sign_convention == "signed"


@pytest.mark.req("REQ-08")
def test_alias_mapping_languages_and_valuta():
    m = _alias(["Bokføringsdato", "Forklaring", "Ut", "Inn", "Saldo", "Valuta"])
    assert m.targets == ["booking_date", "description", "debit", "credit", "balance", "currency"]
    assert m.sign_convention == "debit_credit"
    m = _alias(["Transaktionsdatum", "Beskrivning", "Belopp (SEK)"])
    assert m.targets == ["booking_date", "description", "amount"]  # lone transaction date → booking date
    assert alias_mapping(["Item", "2024", "2023"]) is None


@pytest.mark.req("REQ-08")
@pytest.mark.parametrize(
    ("header", "targets"),
    [
        (
            ["Fecha", "Fecha valor", "Concepto", "Importe", "Saldo"],
            ["booking_date", "value_date", "description", "amount", "balance"],
        ),
        (
            ["Date comptable", "Date de valeur", "Libellé", "Débit", "Crédit", "Solde"],
            ["booking_date", "value_date", "description", "debit", "credit", "balance"],
        ),
        (["Boekingsdatum", "Omschrijving", "Af", "Bij"], ["booking_date", "description", "debit", "credit"]),
        (["Data księgowania", "Opis", "Kwota", "Saldo"], ["booking_date", "description", "amount", "balance"]),
        (
            ["Дата проводки", "Призначення платежу", "Сума", "Залишок"],
            ["booking_date", "description", "amount", "balance"],
        ),
        (["Fecha", "Concepto", "Cargo", "Abono"], ["booking_date", "description", "debit", "credit"]),
    ],
)
def test_alias_mapping_new_languages(header, targets):
    assert _alias(header).targets == targets


@pytest.mark.req("REQ-08")
def test_norm_header_keeps_non_latin_letters():
    assert norm_header("Дата проводки") == "датапроводки"
    assert norm_header(" Libellé ") == "libellé"
    assert norm_header("Data księgowania") == "dataksięgowania"


@pytest.mark.req("REQ-08")
def test_no_duplicate_aliases():
    for field, names in ALIASES.items():
        assert len(names) == len(set(names)), field


@pytest.mark.req("REQ-08")
def test_substring_alias_matches_whole_words_only():
    m = _alias(["Date", "Mandate", "Kontext", "Text", "Amount"])
    assert m.targets == ["booking_date", "extra", "extra", "description", "amount"]
    # containment still works on word boundaries
    assert _alias(["Booking date (UTC)", "Description text", "Belopp (SEK)"]).targets == [
        "booking_date",
        "description",
        "amount",
    ]


@pytest.mark.req("REQ-08")
def test_mapping_problems_and_signature():
    bad = ColumnMapping(header=["a", "b"], targets=["amount", "amount"])
    assert any("twice" in p for p in bad.problems())
    assert header_signature(["Datum", "Text"]) == header_signature([" datum ", "TEXT"])


def _table(header, rows, page=1):
    return SourceTable(page=page, index=1, header=header, rows=rows)


@pytest.mark.req("REQ-08")
def test_apply_mapping_merges_wrapped_lines_and_skips_repeated_header():
    header = ["Datum", "Text", "Belopp", "Saldo"]
    rows = [
        ["2026-10-01", "AUTOGIRO", "-100,00", "900,00"],
        ["", "NORDIC CAR LEASE AB", "", ""],
        ["Datum", "Text", "Belopp", "Saldo"],
        ["2026-10-02", "LÖN", "1 000,00", "1 900,00"],
    ]
    m = _alias(header)
    applied = apply_mapping([_table(header, rows)], m)
    assert [r.values["description"] for r in applied.rows] == ["AUTOGIRO NORDIC CAR LEASE AB", "LÖN"]
    assert (applied.merged_lines, applied.repeated_headers) == (1, 1)


# ------------------------------------------------------------------ normalise

STATEMENT = [
    ["", "Utgående saldo", "", "84 758,08"],
    ["26-09-29", "SWISH BETALNING Prov Aa", "-650,00", "84 758,08"],
    ["26-09-29", "TEST & GRILL DEMO", "-109,00", "85 408,08"],
    ["26-09-28", "RÄNTA TESTLÅN", "−21 304,16", "85 517,08"],
    ["", "Ingående saldo", "", "106 821,24"],
]


def _norm(header, rows, **kw):
    m = kw.pop("mapping", None) or _alias(header)
    return normalise(apply_mapping([_table(header, rows)], m).rows, m, **kw)


@pytest.mark.req("REQ-08")
def test_normalise_newest_first_statement():
    n = _norm(["Bokföringsdag", "Beskrivning", "Belopp", "Saldo"], STATEMENT, default_currency="SEK", account="123")
    assert n.info.source_order == "descending"
    assert [t.description for t in n.transactions] == ["RÄNTA TESTLÅN", "TEST & GRILL DEMO", "SWISH BETALNING Prov Aa"]
    assert n.transactions[0].booking_date == date(2026, 9, 28)
    assert n.transactions[0].amount == Decimal("-21304.16")
    assert n.balance_check.breaks == 0
    assert n.balance_check.pass_rate == 1.0
    assert (n.opening_balance, n.closing_balance) == (Decimal("106821.24"), Decimal("84758.08"))
    assert len(n.skipped) == 2
    assert n.parse_errors == []
    assert n.currency == "SEK"
    assert n.info.currency_source == "statement"
    assert n.info.date_formats["booking_date"] == "%y-%m-%d"


@pytest.mark.req("REQ-08")
def test_balance_break_points_at_wrong_row():
    rows = [r[:] for r in STATEMENT]
    rows[2][2] = "-190,00"
    n = _norm(["Datum", "Text", "Belopp", "Saldo"], rows)
    assert n.balance_check.breaks == 1
    assert "TEST & GRILL DEMO" in n.balance_check.details[0]


@pytest.mark.req("REQ-08")
def test_debit_credit_columns_and_currency_column():
    header = ["Date", "Description", "Money out", "Money in", "Balance", "Currency"]
    rows = [
        ["01/10/2026", "Rent", "1,200.00", "", "800.00", "eur"],
        ["15/10/2026", "Salary", "", "3,000.00", "3,800.00", "EUR"],
    ]
    n = _norm(header, rows)
    assert [t.amount for t in n.transactions] == [Decimal("-1200.00"), Decimal("3000.00")]
    assert n.currency == "EUR"
    assert n.info.currency_source == "column"
    assert n.balance_check.breaks == 0


@pytest.mark.req("REQ-08")
def test_direction_column():
    header = ["Datum", "Text", "Belopp", "D/K", "Saldo"]
    rows = [["2026-10-01", "Hyra", "500,00", "D", "500,00"], ["2026-10-02", "Lön", "200,00", "K", "700,00"]]
    n = _norm(header, rows)
    assert [t.amount for t in n.transactions] == [Decimal("-500.00"), Decimal("200.00")]
    assert n.info.sign_convention == "direction"


@pytest.mark.req("REQ-08")
def test_unsigned_amounts_get_sign_from_balance():
    header = ["Datum", "Text", "Belopp", "Saldo"]
    rows = [["2026-10-01", "A", "100,00", "900,00"], ["2026-10-02", "B", "50,00", "850,00"],
            ["2026-10-03", "C", "25,00", "875,00"]]  # fmt: skip
    n = _norm(header, rows)
    assert [t.amount for t in n.transactions] == [Decimal("100.00"), Decimal("-50.00"), Decimal("25.00")]
    assert n.info.sign_convention is not None
    assert "signs from balance" in n.info.sign_convention


@pytest.mark.req("REQ-08")
def test_extra_columns_parse_errors_and_stable_ids():
    header = ["Reskontradatum", "Text", "Belopp", "Saldo", "Verifikationsnr", "Kategori"]
    rows = [
        ["2026-10-01", "ICA", "-10,00", "90,00", "V1", "Groceries"],
        ["2026-10-01", "ICA", "-10,00", "80,00", "V2", "Groceries"],
        ["2026-13-45", "BAD", "-1,00", "79,00", "V3", ""],
    ]
    n = _norm(header, rows, account="A")
    assert n.transactions[0].extra == {"Verifikationsnr": "V1", "Kategori": "Groceries"}
    assert len(n.parse_errors) == 1
    assert "2026-13-45" in n.parse_errors[0]
    ids = [t.transaction_id for t in n.transactions]
    assert len(set(ids)) == 2  # same date/amount/text twice → occurrence number keeps them apart
    assert ids == [t.transaction_id for t in _norm(header, rows, account="A").transactions]


@pytest.mark.req("REQ-08")
def test_section_headings_are_skipped_not_errors():
    header = ["Bokföringsdag", "Beskrivning", "Belopp (SEK)", "Saldo (SEK)"]
    rows = [
        ["November 2026", "", "", ""],
        ["26-11-27", "LIDL", "-1,00", "9,00"],
        ["", "Summa november 2026", "-1,00", ""],
    ]
    n = _norm(header, rows)
    assert len(n.transactions) == 1
    assert n.parse_errors == []
    assert len(n.skipped) == 2


# ------------------------------------------------------------------ port


@pytest.mark.req("REQ-08")
def test_report_round_trips_through_json():
    n = _norm(["Bokföringsdag", "Beskrivning", "Belopp", "Saldo"], STATEMENT, default_currency="SEK")
    report = StatementReport(transactions=n.transactions, currency=n.currency, opening_balance=n.opening_balance)
    again = StatementReport.model_validate_json(report.model_dump_json())
    assert again == report
    assert '"amount":"-21304.16"' in report.model_dump_json()  # decimals stay exact as strings
    schema = report_json_schema()
    assert "Transaction" in schema["$defs"]
    assert schema["properties"]["schema_version"]["default"] == SCHEMA_VERSION


# ------------------------------------------------------------------ banks

from adapters.banks.toml_registry import TomlBankRegistry  # noqa: E402
from domain.banks import detect_bank, header_text, iban_valid  # noqa: E402

RULES = TomlBankRegistry().rules()


@pytest.mark.req("REQ-08")
def test_iban_checksum():
    assert iban_valid("SE45 5000 0000 0583 9825 7466")
    assert not iban_valid("SE45 5000 0000 0583 9825 7467")
    assert not iban_valid("SE00 TEST 0000 0123 4567 89")


@pytest.mark.req("REQ-08")
def test_bank_from_bic_iban_and_account_details():
    d = detect_bank(
        "SEB\nIBAN: SE45 5000 0000 0583 9825 7466\nBIC ESSESESS\nKonto: 5000-12 345 678\nValuta: SEK", [], RULES
    )
    assert d.accepted
    assert d.info.name == "SEB"
    assert d.info.method == "rule"
    assert d.info.confidence > 0.99
    assert d.account.iban == "SE4550000000058398257466"
    assert d.account.number == "500012345678"
    assert d.account.currency == "SEK"


@pytest.mark.req("REQ-08")
def test_bank_from_clearing_number_alone_is_not_accepted():
    d = detect_bank("Kontoutdrag\nClearingnummer: 6123", [], RULES)
    assert d.info.name == "Handelsbanken"
    assert d.info.confidence == 0.7
    assert not d.accepted


@pytest.mark.req("REQ-08")
def test_bank_name_inside_transactions_is_ignored():
    md = "Kontoutdrag\n\n| Datum | Text |\n|---|---|\n| 2026-01-01 | KONTOAVGIFT HANDELSBANKEN |\n"
    assert "HANDELSBANKEN" not in header_text(md)
    assert detect_bank(md, [], RULES).info.name is None
    html = "<table><tr><td>Nordea</td></tr></table>Swedbank kontoutdrag"
    d = detect_bank(html, [], RULES)
    assert d.info.name == "Swedbank"
    assert d.info.evidence == ["name 'Swedbank' in header text"]


@pytest.mark.req("REQ-08")
def test_competing_evidence_lowers_acceptance():
    d = detect_bank("Swedbank och Nordea", [], RULES)
    assert not d.accepted
    assert {c[0] for c in d.candidates} == {"Swedbank", "Nordea"}


@pytest.mark.req("REQ-08")
def test_known_export_headers():
    swed = [
        "Radnummer",
        "Clearingnummer",
        "Kontonummer",
        "Produkt",
        "Valuta",
        "Bokföringsdag",
        "Transaktionsdag",
        "Valutadag",
        "Referens",
        "Beskrivning",
        "Belopp",
        "Bokfört saldo",
    ]
    assert detect_bank("", [swed], RULES).info.name == "Swedbank"
    revolut = [
        "Type",
        "Product",
        "Started Date",
        "Completed Date",
        "Description",
        "Amount",
        "Fee",
        "Currency",
        "State",
        "Balance",
    ]
    d = detect_bank("", [revolut], RULES)
    assert d.info.name == "Revolut"
    assert d.info.country == "LT"


@pytest.mark.req("REQ-08")
def test_transaction_lines_never_count_as_bank_evidence():
    layer = (
        "Kontoutdrag\nPeriod: 2026-09-28 – 2026-11-27\n"
        "2026-10-01 2026-10-01 ÖVERFÖRING AVANZA ISK -25 000,00 134 062,08\n"
        "2026-09-30 2026-09-30 KONTOAVGIFT HANDELSBANKEN -59,00 80 888,01\n"
        "26-11-27\t26-11-26\tLIDL\t-1,00"
    )
    text = header_text(layer)
    assert "AVANZA" not in text
    assert "HANDELSBANKEN" not in text
    assert "Period" in text
    assert detect_bank(layer, [], RULES).info.name is None


# ------------------------------------------------------------------ benchmark-driven fixes

from domain.banks import printed_bank_names  # noqa: E402
from domain.date_checks import statement_period  # noqa: E402
from domain.mapping import edit_distance  # noqa: E402


@pytest.mark.req("REQ-08")
def test_header_typos_from_ocr_still_map():
    m = _alias(["Reskontratum", "Transaktlonsdatum", "Text", "Belop", "Saldo"])
    assert m.targets == ["booking_date", "value_date", "description", "amount", "balance"]
    assert _alias(["Datum", "Transaktionsdatum", "Text", "Belopp", "Saldo"]).targets[:2] == [
        "booking_date",
        "value_date",
    ]
    assert edit_distance("saldo", "saldo") == 0
    assert edit_distance("reskontratum", "reskontradatum") == 2
    assert alias_mapping(["Item", "2024", "Kvar"]) is None  # short or unrelated words are not "typos"


@pytest.mark.req("REQ-08")
def test_printed_bank_name_overrules_column_evidence():
    hb = [["Reskontradatum", "Transaktionsdatum", "Text", "Belopp", "Saldo"]]
    d = detect_bank("Handels & Sparbanken\nFiktiv sparbank för testning\nKontoutdrag", hb, RULES)
    assert d.info.name is None
    assert not d.accepted
    assert "Handels & Sparbanken" in d.info.evidence[0]
    assert detect_bank("Handelsbanken\nDin bank sedan 1871\nKontoutdrag", hb, RULES).info.name == "Handelsbanken"
    assert printed_bank_names("Norrsken Bank\nFiktiv bank – testdata") == ["Norrsken Bank"]
    assert printed_bank_names("Din bank\nFiktiv sparbank") == []
    footer = "TESTDOKUMENT – skapat från CSV. Inte ett riktigt kontoutdrag. Fiktiv bank."
    assert printed_bank_names(footer) == []  # names never span a full stop


@pytest.mark.req("REQ-08")
def test_statement_period_parsing():
    assert statement_period("Period: 2026-09-28 – 2026-11-27") == (date(2026, 9, 28), date(2026, 11, 27))
    assert statement_period("Periode: 28.09.2026 – 05.10.2026") == (date(2026, 9, 28), date(2026, 10, 5))
    assert statement_period("Period: 26-09-28 – 26-11-27") == (date(2026, 9, 28), date(2026, 11, 27))
    assert statement_period("Kontoutdrag") is None
    assert statement_period("Period: 2026-11-27 – 2026-09-28") is None  # end before start


@pytest.mark.req("REQ-08")
def test_date_check_flags_what_the_balance_chain_cannot():
    header = ["Reskontradatum", "Transaktionsdatum", "Text", "Belopp", "Saldo"]
    rows = [
        ["2026-09-28", "2026-09-28", "A", "-1,00", "99,00"],
        ["2026-10-29", "2026-09-29", "B misread month", "-1,00", "98,00"],
        ["2026-09-30", "2026-09-30", "C", "-1,00", "97,00"],
        ["2026-10-01", "2026-12-24", "D far value date", "-1,00", "96,00"],
    ]
    n = _norm(header, rows, period=(date(2026, 9, 28), date(2026, 10, 5)))
    assert n.balance_check.breaks == 0  # amounts are fine: only the dates are wrong
    assert n.date_check.flagged == 2
    assert n.date_check.checked == 4
    reasons = " ".join(n.date_check.details)
    assert "B misread month" in reasons
    assert "D far value date" in reasons
    assert "value date" in reasons
    assert n.break_pages == {1}
    clean = _norm(header, [rows[0], rows[2]], period=(date(2026, 9, 28), date(2026, 10, 5)))
    assert clean.date_check.flagged == 0
    outside = _norm(header, [["2027-01-15", "2027-01-15", "X", "-1,00", "99,00"]],
                    period=(date(2026, 9, 28), date(2026, 10, 5)))  # fmt: skip
    assert outside.date_check.flagged == 1
    assert "outside the statement period" in outside.date_check.details[0]
