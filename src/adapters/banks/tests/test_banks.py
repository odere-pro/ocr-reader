# pii-scan: synthetic
from datetime import date

import pytest

from adapters.banks.toml_registry import TomlBankRegistry
from domain.kernel.values import statement_period
from domain.statement.banks import BankRule, detect_bank, header_text

NORDEA = BankRule(name="Nordea", country="SE", names=["Nordea"])
NORDEA_BIC = BankRule(name="Nordea", country="SE", names=["Nordea"], bic=["NDEASESS"], clearing=[(3300, 3300)])


def _statement() -> str:
    head = ["Kontoutdrag", "Kontoinnehavare Anna", "Period 2024-01", "Sida 1", "", "Datum Text Belopp"]
    rows = ["2024-01-02 Lön 100,00", "2024-01-03 ICA 12,50"]
    wrapped = ["BETALNING TILL NORDEA FINANS", "mer text", "ännu text", "och mer", "fortfarande", "sista"]
    foot = ["a", "b", "c", "d", "e", "Sida 1 av 1"]
    return "\n".join(head + rows + wrapped + rows + foot)


@pytest.mark.req("REQ-09")
def test_wrapped_counterparty_body_line_is_not_header_text():
    assert "NORDEA" not in header_text(_statement())


@pytest.mark.req("REQ-09")
def test_wrapped_counterparty_does_not_award_bank_name():
    det = detect_bank(_statement(), [], [NORDEA])
    assert det.candidates == []


@pytest.mark.req("REQ-09")
def test_preamble_and_edges_are_kept():
    text = header_text("Nordea Bank Abp\n" + _statement() + "\nBIC NDEASESS")
    assert "Nordea Bank Abp" in text
    assert "BIC NDEASESS" in text


ROW = "2024-01-02 Lön 100,00"


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize(
    "wrapped", ["BETALNING TILL NORDEA FINANS", "ÖVERFÖRING\nNORDEA FINANS", "SWIFT NORDEA FINANS"]
)
def test_wrapped_line_after_the_last_row_is_no_name_evidence(wrapped):
    det = detect_bank(header_text(f"Kontoutdrag\n{ROW}\n{ROW}\n{wrapped}"), [], [NORDEA])
    assert det.candidates == []


@pytest.mark.req("REQ-09")
def test_wrapped_line_between_rows_near_the_page_top_is_dropped():
    det = detect_bank(header_text(f"{ROW}\nBETALNING TILL NORDEA FINANS\nBIC NDEASESS\n{ROW}"), [], [NORDEA_BIC])
    assert det.candidates == []


@pytest.mark.req("REQ-09")
def test_footer_codes_still_count_and_survive_a_second_pass():
    foot = "Nordea Bank Abp\nBIC/SWIFT:\tNDEASESS\nClearingnummer: 3300\nKontonummer: 3300 12 345 678\nValuta: SEK"
    foot += "\nIBAN: SE45 5000 0000 0583 9825 7466"
    once = header_text(f"Kontoutdrag\n{ROW}\n{foot}")
    assert "Nordea" not in once
    assert header_text(once) == once
    det = detect_bank(once, [], [NORDEA_BIC])
    assert det.candidates == [("Nordea", 0.985, ["BIC NDEASESS", "clearing number 3300"])]
    assert det.account.iban == "SE4550000000058398257466"
    assert det.account.number == "330012345678"
    assert det.account.currency == "SEK"


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize("header", ["Bokf dag Valutadag Saldo SEK", "Bokf dag Valuta dag Belopp"])
def test_date_column_header_is_no_currency(header):
    assert detect_bank(f"Kontoutdrag\n{header}\n{ROW}", [], []).account.currency is None


@pytest.mark.req("REQ-09")
def test_footer_bic_that_spells_a_bank_name_is_no_name_evidence():
    swedbank = BankRule(name="Swedbank", names=["Swedbank"])
    assert detect_bank(header_text(f"{ROW}\nUTLANDSBETALNING SWIFT\nSWEDBANK"), [], [swedbank]).candidates == []


@pytest.mark.req("REQ-09")
def test_footer_period_survives():
    text = header_text(f"Kontoutdrag\n{ROW}\nPeriod: 2024-01-01 - 2024-01-31")
    assert statement_period(text) == (date(2024, 1, 1), date(2024, 1, 31))


HANDELSBANKEN = BankRule(name="Handelsbanken", country="SE", names=["Handelsbanken"], iban_codes=["600"])
DE_IBAN = "DE89370400440532013000"
SE_IBAN = "SE3550000000054910000003"


@pytest.mark.req("REQ-09")
def test_footer_iban_of_another_country_is_not_the_account():
    det = detect_bank(f"Handelsbanken\n{ROW}\nIBAN {DE_IBAN}", [], [HANDELSBANKEN])
    assert det.info.name == "Handelsbanken"
    assert det.account.iban is None


@pytest.mark.req("REQ-09")
def test_footer_iban_with_another_bank_code_is_not_the_account():
    assert detect_bank(f"Handelsbanken\n{ROW}\nIBAN {SE_IBAN}", [], [HANDELSBANKEN]).account.iban is None


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize("rules", [[], [BankRule(name="SEB", country="SE", names=["SEB"], iban_codes=["500"])]])
def test_footer_iban_alone_cannot_vouch_for_itself(rules):
    det = detect_bank(f"Kontoutdrag\n{ROW}\nIBAN {SE_IBAN}", [], rules)
    assert det.account.iban is None
    assert bool(det.candidates) is bool(rules)


@pytest.mark.req("REQ-09")
def test_own_footer_iban_is_found_behind_a_counterparty_one():
    rule = BankRule(name="SEB", country="SE", names=["SEB"], iban_codes=["500"])
    once = header_text(f"SEB\n{ROW}\nIBAN {DE_IBAN}\nSida 1 av 1\nIBAN {SE_IBAN}")
    assert header_text(once) == once
    assert detect_bank(once, [], [rule]).account.iban == SE_IBAN


@pytest.mark.req("REQ-09")
def test_header_iban_is_the_account_whatever_the_footer_says():
    det = detect_bank(f"Handelsbanken\nIBAN {DE_IBAN}\n{ROW}\nIBAN {SE_IBAN}", [], [HANDELSBANKEN])
    assert det.account.iban == DE_IBAN


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize(
    "line",
    [
        "Saldo 2024-01-31 1 234,56 SEK",
        "Utskriven 2024-02-01 Saldo 1 234,56",
        "Utskriven av Anna 2024-02-01 kl 09.15",
        "2024-01-31 Utgående saldo 1 234,56 SEK",
        "Period: 01.01.2024 - 31.01.2024",
        "Saldo\t2024-01-31\t1 234,56",
        "Kontohavare Anna 2024-01-31 disponibelt 1 234,56",
    ],
)
def test_header_line_with_a_date_and_an_amount_does_not_end_the_header(line):
    page = f"{line}\nNordea Bank Abp\nIBAN: SE45 5000 0000 0583 9825 7466\nKontonummer: 3300 12 345 678\n"
    page += f"Datum Text Belopp Saldo\n{ROW}\nBETALNING TILL SWEDBANK\n{ROW}"
    once = header_text(page)
    assert header_text(once) == once
    det = detect_bank(once, [], [NORDEA, BankRule(name="Swedbank", names=["Swedbank"])])
    assert [c[0] for c in det.candidates] == ["Nordea"]
    assert det.account.iban == "SE4550000000058398257466"
    assert det.account.number == "330012345678"


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize(
    "row", [ROW, "2024-01-02 Saldo lån 500,00", "Kortköp 2024-01-02 ICA 100,00", "2024-01-02 100,00"]
)
def test_wrapped_line_under_the_first_row_is_no_evidence(row):
    page = f"Datum Text Belopp\n{row}\nBETALNING TILL NORDEA FINANS\nIBAN {SE_IBAN}\n{ROW}"
    det = detect_bank(header_text(page), [], [NORDEA])
    assert det.candidates == []
    assert det.account.iban is None


@pytest.mark.req("REQ-09")
def test_row_above_a_second_column_header_keeps_its_wrapped_line_out():
    page = f"{ROW}\nBETALNING TILL NORDEA FINANS\nDatum Text Belopp\n{ROW}"
    assert detect_bank(page, [], [NORDEA]).candidates == []


@pytest.mark.req("REQ-09")
def test_page_with_no_loose_rows_keeps_its_footer():
    assert detect_bank("<table><tr><td>x</td></tr></table>\nNordea Bank Abp", [], [NORDEA]).info.name == "Nordea"


HB_OWN, HB_OTHER = "SE7160000000000123456789", "SE2360000000000987654321"


def _iban(page: str) -> str | None:
    once = header_text(page)
    assert header_text(once) == once
    assert detect_bank(page, [], [HANDELSBANKEN]).account == detect_bank(once, [], [HANDELSBANKEN]).account
    return detect_bank(once, [], [HANDELSBANKEN]).account.iban


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize("pair", [(HB_OWN, HB_OTHER), (HB_OTHER, HB_OWN)])
def test_two_footer_ibans_of_one_bank_are_no_account(pair):
    assert _iban(f"Handelsbanken\n{ROW}\nTill {pair[0]}\nSida 1\nIBAN {pair[1]}") is None


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize("pair", [(HB_OWN, HB_OTHER), (HB_OTHER, HB_OWN)])
def test_two_header_ibans_of_one_bank_are_no_account(pair):
    assert _iban(f"Handelsbanken\n{pair[0]}\nBetalning till IBAN {pair[1]}\n{ROW}") is None
    assert _iban(f"Handelsbanken\nIBAN: {pair[0]}\nIBAN: {pair[1]}\n{ROW}") is None


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize("label", ["IBAN:", "Kontonummer", "Konto / IBAN:", "Account IBAN"])
def test_labelled_header_iban_is_the_account_among_several(label):
    lines = [f"Betalning till IBAN {HB_OTHER}", f"{label} {HB_OWN}"]
    for page in (lines, lines[::-1]):
        assert _iban("\n".join(["Handelsbanken", *page, ROW])) == HB_OWN


@pytest.mark.req("REQ-09")
def test_one_iban_printed_twice_is_the_account():
    assert _iban(f"Handelsbanken\nIBAN {HB_OWN}\n{HB_OWN}\n{ROW}\nTill {HB_OTHER}") == HB_OWN
    assert _iban(f"Handelsbanken\n{ROW}\nIBAN {HB_OWN}\nIBAN {HB_OWN}") == HB_OWN


@pytest.mark.req("REQ-09")
def test_header_iban_of_the_bank_is_the_account_beside_one_of_another():
    assert _iban(f"Handelsbanken\n{DE_IBAN}\n{HB_OWN}\n{ROW}") == HB_OWN


@pytest.mark.req("REQ-09")
def test_label_for_something_else_is_not_the_account():
    assert _iban(f"Handelsbanken\n{HB_OWN}\nKonto för utlandsbetalning {DE_IBAN}\n{ROW}") == HB_OWN
    assert _iban(f"Handelsbanken\n{HB_OWN}\nIBAN: {DE_IBAN}\n{ROW}") == HB_OWN
    assert _iban(f"Handelsbanken\n{HB_OWN}\nKonto för skatt: {HB_OTHER}\n{ROW}") is None


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize(
    "foot",
    [
        "Överföring till konto 5555 12 345 67",
        "KONTO 5555 12 345 67",
        "Plusgirokonto: 12 34 56-7",
        "Bankgirokonto 123-45678",
        "Transfer to account 12345678",
        "Kontonummer: 5555 12 345 67\nKontonummer: 6666 12 345 67",
    ],
)
def test_footer_number_that_may_be_anothers_is_not_the_account(foot):
    assert detect_bank(header_text(f"Handelsbanken\n{ROW}\n{foot}"), [], [HANDELSBANKEN]).account.number is None
    page = f"Handelsbanken\nKonto 6000 123 456 789\n{ROW}\n{foot}"
    assert detect_bank(page, [], [HANDELSBANKEN]).account.number == "6000123456789"


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize(
    "foot", ["Kontonummer 6000 123 456 789", "Kontonr: 6000 123 456 789", "Konto: 6000 123 456 789",
             "Account number 6000 123 456 789", "Sida 1\tKontonummer: 6000 123 456 789\nKonto: 6000-123-456-789"]
)  # fmt: skip
def test_labelled_footer_number_is_the_account(foot):
    once = header_text(f"Handelsbanken\n{ROW}\n{foot}")
    assert header_text(once) == once
    assert detect_bank(once, [], [HANDELSBANKEN]).account.number == "6000123456789"


HB_PDF_HEADER = [
    "Trans referens",
    "Resk dag",
    "Valutadag",
    "Text/Id nr",
    "Trans belopp SEK",
    "Saldo SEK",
    "Trans dag",
    "Bokf dag",
]


@pytest.mark.req("REQ-09")
def test_handelsbanken_pdf_header_alone_names_the_bank():
    found = detect_bank("Kontoutdrag", [HB_PDF_HEADER], TomlBankRegistry().rules())
    assert (found.info.name, found.accepted) == ("Handelsbanken", True)
