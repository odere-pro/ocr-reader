# pii-scan: synthetic
"""Bank files: the bank and the account come from the statements' own facts, never from a counterparty's."""

from __future__ import annotations

import pytest

from adapters.banks.toml_registry import TomlBankRegistry
from adapters.readers import FileReader
from application.inspect import inspect_document
from domain.account_split import only_account
from domain.document import DocPage, SourceTable
from domain.report import AccountInfo

from .test_account_split import B_ONE, _is_merged, _sek
from .test_bank_file_report import _parse
from .test_bank_file_statements import IBAN_A, IBAN_B, MT_ONE, MT_TWO, ONE, TWO, _gate, _ofx
from .test_camt053 import _doc as camt_doc

BARE = "<IBAN>" + IBAN_A + "</IBAN>"
NUMBER = "<Othr><Id>1234567</Id></Othr>"
FOREIGN_IBAN = "DE89370400440532013000"


def _with_servicer(body: str, bic: str, tag: str = "BICFI") -> str:
    return body.replace("</Id></Acct>", f"</Id><Svcr><FinInstnId><{tag}>{bic}</{tag}></FinInstnId></Svcr></Acct>")


def _key(name: str, data: bytes) -> str | None:
    return _parse(name, data).report.bank.key


# ------------------------------------------------------------------ the bank


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize(
    ("name", "data", "key"),
    [
        ("iban.xml", camt_doc(ONE), "seb"),
        ("bicfi.xml", camt_doc(_with_servicer(ONE.replace(BARE, NUMBER), "SWEDSESS")), "swedbank"),
        ("bic.xml", camt_doc(_with_servicer(ONE.replace(BARE, NUMBER), "SWEDSESSXXX", "BIC")), "swedbank"),
        ("both.xml", camt_doc(_with_servicer(ONE, "ESSESESS")), "seb"),
        ("iban.sta", _sek(MT_ONE, IBAN_A).encode(), "seb"),
        ("bic.sta", _sek(MT_ONE, "SWEDSESS/1111222").encode(), "swedbank"),
        ("iban.ofx", _ofx(("STMTRS", IBAN_A, "SEK", "-1.00")), "seb"),
        ("split.xml", camt_doc(ONE, TWO.replace(IBAN_A, IBAN_B)), "seb"),
        ("split.sta", (_sek(MT_ONE, IBAN_A) + _sek(MT_TWO, IBAN_B)).encode(), "seb"),
    ],
)
def test_the_statements_own_iban_and_bic_name_the_bank(name: str, data: bytes, key: str) -> None:
    result = _parse(name, data)
    assert result.report.bank.key == key
    assert (result.metadata.status, result.metadata.quality.straight_through) == ("ok", True)


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("foreign.xml", camt_doc(ONE.replace(IBAN_A, FOREIGN_IBAN))),
        ("two-banks.xml", camt_doc(ONE, _with_servicer(B_ONE.replace(f"<IBAN>{IBAN_B}</IBAN>", NUMBER), "SWEDSESS"))),
        ("two-banks.sta", (_sek(MT_ONE, IBAN_A) + _sek(MT_TWO, "SWEDSESS/1111222")).encode()),
        ("one-silent.xml", camt_doc(ONE, TWO.replace(BARE, NUMBER))),
        ("own-conflict.xml", camt_doc(_with_servicer(ONE, "SWEDSESS"))),
        ("bankid.ofx", _ofx(("STMTRS", "5000111", "SEK", "-1.00"))),
    ],
)
def test_statements_that_do_not_all_point_at_one_bank_name_none(name: str, data: bytes) -> None:
    result = _parse(name, data)
    assert (result.report.bank.name, result.report.bank.key) == (None, None)
    assert not result.metadata.quality.straight_through


AGENT = "<RltdAgts><CdtrAgt><FinInstnId><BICFI>SWEDSESS</BICFI></FinInstnId></CdtrAgt></RltdAgts>"
PARTY = f"<RltdPties><CdtrAcct><Id><IBAN>{IBAN_A}</IBAN></Id><Svcr><FinInstnId><BIC>SWEDSESS</BIC></FinInstnId></Svcr>"


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize("account", [NUMBER, f"<IBAN>{FOREIGN_IBAN}</IBAN>"])
def test_a_counterpartys_codes_never_name_the_bank(account: str) -> None:
    body = ONE.replace(BARE, account).replace("<RmtInf>", f"{AGENT}{PARTY}</CdtrAcct></RltdPties><RmtInf>")
    result = _parse("c.xml", camt_doc(body))
    assert result.report.bank.key is None
    assert IBAN_A not in result.report.account.model_dump_json()


@pytest.mark.req("REQ-09")
def test_a_counterparty_never_outvotes_the_account() -> None:
    body = ONE.replace("<RmtInf>", f"{AGENT}<RmtInf>")
    assert _key("c.xml", camt_doc(body)) == "seb"


@pytest.mark.req("REQ-09")
def test_mt940_details_never_name_the_bank() -> None:
    text = MT_ONE.replace("ACC", "1111222").replace(":86:A", f":86:SWEDSESS/{IBAN_A}")
    assert _key("a.sta", text.encode()) is None


@pytest.mark.req("REQ-09")
def test_ofx_counterparty_iban_never_names_the_bank() -> None:
    data = _ofx(("STMTRS", "1111222", "SEK", "-1.00")).replace(b"<ACCTID>777", b"<ACCTID>" + IBAN_A.encode())
    assert _key("a.ofx", data) is None


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize(
    "text",
    [
        _sek(MT_ONE, IBAN_A) + _sek(MT_TWO, "1111222"),
        _sek(MT_TWO, IBAN_A) + _sek(MT_ONE, ""),
        _sek(MT_ONE, FOREIGN_IBAN).replace(":20:A", ":20:SEB"),
        _sek(MT_ONE, "1111222").replace(":20:A", ":20:SEB"),
        _sek(MT_ONE, "1111222").replace(":20:A", f":20:{IBAN_A}"),
        _sek(MT_ONE, "1111222").replace(":20:A", ":20:ESSESESS"),
    ],
    ids=["one-silent", "one-unknown", "foreign-iban", "name-in-20", "iban-in-20", "bic-in-20"],
)
def test_the_text_of_an_mt940_message_never_names_the_bank(text: str) -> None:
    assert _key("a.sta", text.encode()) is None
    assert inspect_document(FileReader(dpi=72), TomlBankRegistry(), text.encode(), "a.sta").bank.name is None


@pytest.mark.req("REQ-09")
def test_a_stored_recipe_never_names_the_bank_of_a_bank_file() -> None:
    from adapters.recipes import MemoryRecipeStore
    from domain.mapping import alias_mapping
    from domain.recipe import recipe_from_mapping

    from .test_use_case import req, service

    data = _sek(MT_ONE, "1111222").replace(":20:A", ":20:SEB").encode()
    mapping = alias_mapping(FileReader().read(data, "a.sta").document.tables[0].header)
    assert mapping is not None
    recipes = MemoryRecipeStore()
    recipes.save(recipe_from_mapping(mapping, "mt940", origin="manual", bank="SEB"), None)
    svc, _, _ = service(recipes=recipes)
    result = svc.parse(req("a.sta", data))
    assert (result.metadata.recipe.method, result.report.bank.name) == ("recipe", None)


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize("second", ["", f"{IBAN_B[-11:]}"], ids=["unknown", "maybe-the-same"])
def test_an_unsplit_mt940_names_no_account_for_all_its_rows(second: str) -> None:
    result = _parse("a.sta", (_sek(MT_ONE, IBAN_B) + _sek(MT_TWO, second)).encode())
    [entry] = result.report.accounts
    assert _is_merged(result)
    assert (entry.account.iban, entry.account.number) == (None, None)
    assert result.report.account == entry.account
    assert IBAN_B not in result.csv


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize("written", [f"{IBAN_A}SEK", f"SEBABCDE/{IBAN_A}SEK", "SE45 5000 0000 0583 9825 7466 SEK"])
def test_a_currency_behind_an_iban_is_no_part_of_it(written: str) -> None:
    text = _sek(MT_ONE, IBAN_A) + _sek(MT_TWO, written)
    result = _parse("a.sta", text.encode())
    assert result.metadata.status == "ok", result.metadata.quality.gates
    assert [(a.account.iban, a.rows) for a in result.report.accounts] == [(IBAN_A, 2)]


@pytest.mark.req("REQ-09")
def test_a_currency_behind_an_iban_that_is_not_the_statements_fails() -> None:
    result = _parse("a.sta", MT_ONE.replace("ACC", f"{IBAN_A}SEK").encode())
    assert result.metadata.status == "needs_review"


@pytest.mark.req("REQ-09")
def test_one_number_with_two_bics_in_one_message_is_unclear() -> None:
    text = MT_ONE.replace(":25:ACC", ":25:DEUTDEFF/1111222\n:25:SWEDSESS/1111222")
    page = FileReader().read(text.encode(), "a.sta").document.pages[0]
    assert page.is_unclear
    assert _parse("a.sta", text.encode()).metadata.status == "needs_review"


SEB_ROW = ("STMTRS", "1111222", "SEK", "-1.00")


def _signed_on(org: str, *blocks: tuple[str, str, str, str], xml: bool = False) -> bytes:
    """An OFX file whose sign-on block names its issuer; leaf tags are unclosed in SGML."""
    close = "</ORG>" if xml else "\n"
    head = f"<OFX><SIGNONMSGSRSV1><SONRS><FI><ORG>{org}{close}<FID>1</FI></SONRS></SIGNONMSGSRSV1>"
    data = _ofx(*(blocks or (SEB_ROW,))).replace(b"<OFX>", head.encode(), 1)
    return data.replace(b"OFXHEADER:100\nDATA:OFXSGML\n\n", b'<?xml version="1.0"?>') if xml else data


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize("xml", [False, True], ids=["sgml", "xml"])
@pytest.mark.parametrize(
    ("org", "key"),
    [
        ("SEB", "seb"),
        (" seb ", "seb"),
        ("Skandinaviska  Enskilda Banken", "seb"),
        ("SPARBANKEN", "swedbank"),
        ("SEB Kort", None),
        ("My SEB", None),
        ("", None),
    ],
)
def test_the_ofx_issuer_names_the_bank_only_by_an_exact_name(org: str, key: str | None, xml: bool) -> None:
    assert _key("a.ofx", _signed_on(org, xml=xml)) == key


@pytest.mark.req("REQ-09")
def test_the_ofx_issuer_names_the_bank_of_every_account() -> None:
    result = _parse("a.ofx", _signed_on("SEB", SEB_ROW, ("STMTRS", "3333444", "SEK", "2.00")))
    assert (result.report.bank.key, len(result.report.accounts)) == ("seb", 2)
    assert result.metadata.quality.straight_through


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize(
    ("org", "account", "key"),
    [("SEB", IBAN_A, "seb"), ("Swedbank", IBAN_A, None), ("SEB", FOREIGN_IBAN, None), ("Other", IBAN_A, "seb")],
    ids=["agree", "differ", "iban-of-no-registered-bank", "unknown-name"],
)
def test_an_ofx_issuer_never_overrules_the_account_iban(org: str, account: str, key: str | None) -> None:
    assert _key("a.ofx", _signed_on(org, ("STMTRS", account, "SEK", "-1.00"))) == key


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize(
    "data",
    [
        _ofx(SEB_ROW).replace(b"<NAME>N1", b"<PAYEE><ORG>SEB\n<NAME>N1</PAYEE>"),
        _ofx(SEB_ROW).replace(b"<ACCTID>777", b"<ACCTID>777<ORG>SEB"),
        _ofx(SEB_ROW).replace(b"<NAME>N1", b"<SONRS><FI><ORG>SEB</FI></SONRS><NAME>N1"),
        _ofx(SEB_ROW).replace(b"<OFX>", b"<OFX><FI><ORG>SEB</FI>"),
        _ofx(SEB_ROW).replace(b"<OFX>", b"<OFX><SONRS><ORG>SEB</SONRS>"),
        _ofx(SEB_ROW).replace(b"<OFX>", b"<OFX><SONRS><FI></FI></SONRS><FI><ORG>SEB</FI>"),
        _signed_on("SEB").replace(b"</SIGNONMSGSRSV1>", b"<SONRS><FI><ORG>Swedbank</FI></SONRS></SIGNONMSGSRSV1>"),
    ],
    ids=["payee", "other-account", "in-an-entry", "no-sign-on", "no-fi", "after-sign-on", "two-issuers"],
)
def test_an_org_elsewhere_names_no_bank(data: bytes) -> None:
    assert _key("a.ofx", data) is None


@pytest.mark.req("REQ-09")
def test_inspect_names_the_same_bank() -> None:
    result = inspect_document(FileReader(dpi=72), TomlBankRegistry(), camt_doc(ONE), "a.xml")
    assert result.bank.name == "SEB"


@pytest.mark.req("REQ-09")
def test_a_doubtful_file_still_fails_multi_account_with_its_bank() -> None:
    result = _parse("unknown.xml", camt_doc(ONE, TWO.replace(IBAN_A, ""), B_ONE))
    assert _is_merged(result)
    gate = _gate(result)
    assert gate is not None
    assert "statement of an unknown account" in gate.detail
    assert result.report.account == AccountInfo(currency="SEK")  # no account is right for all of its rows


@pytest.mark.req("REQ-09")
def test_no_recipe_is_learned_from_a_bank_file() -> None:
    from .test_bank_file_statements import _camt

    rows = [("5.00", "CRDT", f"2024-03-0{d}") for d in range(1, 5)]
    assert not _parse("a.xml", camt_doc(_camt("10.00", rows, "30.00"))).metadata.recipe.saved


# ------------------------------------------------------------------ the account


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize(
    ("name", "data", "expected"),
    [
        ("a.xml", camt_doc(ONE), (IBAN_A, None, "SEK")),
        ("n.xml", camt_doc(ONE.replace(BARE, NUMBER)), (None, "1234567", "SEK")),
        ("a.sta", MT_ONE.replace("ACC", "1111222").encode(), (None, "1111222", "EUR")),
        ("i.sta", MT_ONE.replace("ACC", IBAN_A).encode(), (IBAN_A, None, "EUR")),
        ("a.ofx", _ofx(("STMTRS", "1111222", "SEK", "-1.00")), (None, "1111222", "SEK")),
        ("j.xml", camt_doc(ONE, TWO), (IBAN_A, None, "SEK")),
    ],
)
def test_a_file_of_one_account_names_it(name: str, data: bytes, expected: tuple) -> None:
    result = _parse(name, data)
    assert result.metadata.status == "ok", result.metadata.quality.gates
    [entry] = result.report.accounts
    assert (entry.account.iban, entry.account.number, entry.account.currency) == expected
    assert result.report.account == entry.account
    assert f",{entry.account.iban or entry.account.number}," in result.csv


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize(
    ("name", "parts", "whole"),
    [
        ("a.xml", [camt_doc(ONE), camt_doc(TWO.replace(IBAN_A, IBAN_B))], camt_doc(ONE, TWO.replace(IBAN_A, IBAN_B))),
        (
            "a.sta",
            [MT_ONE.encode(), MT_TWO.replace("ACC", "OTHER").encode()],
            (MT_ONE + MT_TWO.replace("ACC", "OTHER")).encode(),
        ),
        (
            "i.sta",
            [_sek(MT_ONE, IBAN_A).encode(), _sek(MT_TWO, IBAN_B).encode()],
            (_sek(MT_ONE, IBAN_A) + _sek(MT_TWO, IBAN_B)).encode(),
        ),
        (
            "a.ofx",
            [_ofx(("STMTRS", "1111222", "SEK", "-1.00")), _ofx(("STMTRS", "3333444", "SEK", "-1.00"))],
            _ofx(("STMTRS", "1111222", "SEK", "-1.00"), ("STMTRS", "3333444", "SEK", "-1.00")),
        ),
    ],
    ids=["camt053", "mt940", "mt940_iban", "ofx"],
)
def test_ids_are_the_same_in_a_file_of_one_account_and_of_several(name: str, parts: list[bytes], whole: bytes) -> None:
    def key(t) -> tuple:
        return (t.account_index, t.amount, t.transaction_id)

    if name == "a.ofx":  # the fixture numbers names and days by place
        parts = [parts[0], parts[1].replace(b"2026090" + b"1", b"20260902").replace(b"N1", b"N2").replace(b"T1", b"T2")]
    alone = [(i, t.amount, t.transaction_id) for i, p in enumerate(parts) for t in _parse(name, p).report.transactions]
    assert [key(t) for t in _parse(name, whole).report.transactions] == alone


def _page(account: str | None, currency: str | None = "SEK") -> DocPage:
    return DocPage(1, "sheet", tables=[SourceTable(1, 1, ["Date"], [["x"]])], account=account, currency=currency)


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize("field", [":20:", ":20:A\n:28C:"])
@pytest.mark.parametrize("own", [IBAN_A, "1111222"])
def test_the_statements_own_account_goes_before_any_header_text(own: str, field: str) -> None:
    plain = _sek(MT_ONE, own)
    quoted = plain.replace(":20:A\n", f"{field}IBAN {IBAN_B} konto 99988877 valuta EUR\n")
    result, expected = _parse("a.sta", quoted.encode()), _parse("a.sta", plain.encode())

    assert result.report.account == result.report.accounts[0].account == expected.report.account
    assert (result.report.account.iban or result.report.account.number) == own
    assert result.csv == expected.csv
    assert [t.transaction_id for t in result.report.transactions] == [
        t.transaction_id for t in expected.report.transactions
    ]


@pytest.mark.req("REQ-09")
def test_pages_of_no_or_of_several_accounts_name_none() -> None:
    assert only_account([_page(None)]) is None
    assert only_account([_page("1111222"), _page("3333444")]) is None
    assert only_account([_page("1111222"), _page(None)]) is None
    assert only_account([]) is None
