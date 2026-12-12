"""Bank files whose free text looks like markup or a tag: no entry is added, hidden or relabelled by it."""

from __future__ import annotations

import time

import pytest

from adapters.readers import mt940, ofx

from .test_bank_file_integrity import GOOD_TXN, _failed, _needs_review, _ofx_txn, _ofx_txns
from .test_bank_file_report import _parse

OTHER_TXN = _ofx_txn("-6.00")

# ------------------------------------------------------------------ OFX comments and CDATA


def _ofx_rows(*txns: str) -> list[tuple[str, str]]:
    """(description, amount) per row."""
    return [(row[2], row[3]) for row in ofx.read_ofx(_ofx_txns(*txns))[1:]]


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize(
    "comment",
    ["<!-- note -->", "<!-- note --> <!-- > -->", "<!-- <![CDATA[ -->"],
)
def test_ofx_comment_is_no_entry(comment: str) -> None:
    data = _ofx_txns(comment, GOOD_TXN, comment)
    assert [row[2] for row in ofx.read_ofx(data)[1:]] == ["GOOD"]
    result = _parse("a.ofx", data.replace(b"</BANKTRANLIST>", f"{OTHER_TXN}</BANKTRANLIST>".encode()))
    assert [t.amount for t in result.report.transactions] == [-5, -6]
    assert result.metadata.status == "ok", result.metadata.quality.gates


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize(
    "comment", [f"<!-- {OTHER_TXN} -->", f"<!-->{OTHER_TXN}<!-- x -->", "<!-- </BANKTRANLIST> -->"]
)
def test_ofx_comment_around_an_entry_needs_review_and_adds_no_row(comment: str) -> None:
    result = _needs_review("a.ofx", _ofx_txns(comment, GOOD_TXN))
    assert "no_parse_errors" in _failed(result)
    assert [t.amount for t in result.report.transactions] == [-5]


@pytest.mark.req("REQ-03")
def test_ofx_comment_inside_a_value_does_not_cut_it() -> None:
    assert _ofx_rows(_ofx_txn("-1<!-- x -->0.00", extra="<!-- note --> bar")) == [("BAD bar", "-10.00")]


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize(
    ("name", "shown"),
    [
        ("<![CDATA[Cafe]]>", "Cafe"),
        ("<![CDATA[Cafe & <b>Bar</b>]]>", "Cafe & <b>Bar</b>"),
        ("A <![CDATA[ B ]]>C", "A B C"),
        ("<![CDATA[a <!-- b]]>", "a <!-- b"),
        ("<![CDATA[a --> b <!-- c]]> d", "a --> b <!-- c d"),
        ("<![CDATA[&amp;]]>&amp;", "&amp;&"),
        ("<![CDATA[]]>", ""),
    ],
)
def test_ofx_cdata_is_text(name: str, shown: str) -> None:
    txn = GOOD_TXN.replace("GOOD", name).replace("-5.00", "<![CDATA[-5.00]]>")
    assert _ofx_rows(txn, OTHER_TXN) == [(shown, "-5.00"), ("BAD", "-6.00")]


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize(
    ("head", "tail"),
    [
        ("<!-- ", ""),  # no end
        ("<![CDATA[", ""),
        ("<!-- <![CDATA[ ]]>", ""),
        ("<![CDATA[", "]]>"),  # entries as text
        ("<STMTTRN><DTPOSTED>20260901<TRNAMT>-5.00<NAME>a <!-- b</STMTTRN>", "<STMTTRN><NAME> --> c</STMTTRN>"),
        ("<STMTTRN><DTPOSTED>20260901<TRNAMT>-5.00<NAME>a <![CDATA[ b</STMTTRN>", "<STMTTRN><NAME> ]]> c</STMTTRN>"),
        ("<STMTTRN><DTPOSTED>20260901<TRNAMT>-5.00<NAME>a <!-- b</STMTTRN>", " --> c"),
        ("<ORG>a <!-- b", "<STMTTRN><DTPOSTED>20260901<TRNAMT>-5.00<NAME> --> c</STMTTRN>"),
    ],
)
def test_ofx_markup_that_may_hide_entries_needs_review(head: str, tail: str) -> None:
    result = _needs_review("a.ofx", _ofx_txns(GOOD_TXN, head, OTHER_TXN, tail, _ofx_txn("-7.00")))
    assert "no_parse_errors" in _failed(result)


@pytest.mark.req("REQ-03")
def test_ofx_markup_without_an_end_still_shows_the_entries() -> None:
    for opener in ("<!-- ", "<![CDATA["):
        assert [a for _, a in _ofx_rows(GOOD_TXN, opener, OTHER_TXN)][:2] == ["-5.00", "-6.00"]


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize("piece", ["<!--", "<![CDATA[", "<!-- -->", "<![CDATA[]]>", "<!--<STMTTRN>-->", "<!", "-->"])
def test_ofx_markup_cost_grows_with_the_size_only(piece: str) -> None:
    plain, _ = ofx._plain_text(piece * 200_000)  # a quadratic scan would take hours
    assert len(plain) <= 5 * len(piece) * 200_000


# ------------------------------------------------------------------ MT940


def _mt940(details: str, *, closing: str = "90,00", after: str = "") -> bytes:
    text = f":20:S\n:25:ACC/1\n:60F:C240101EUR100,00\n:61:2401020102D10,00NTRFREF\n{details}"
    return f"{text}:62F:C240102EUR{closing}\n{after}".encode()


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize("balance", ["", ":64:C240102EUR90,00\n", ":65:C240103EUR90,00\n"])
def test_mt940_statement_details_are_no_entry_details(balance: str) -> None:
    result = _parse("a.sta", _mt940("", after=f"{balance}:86:statement info\nmore\n"))
    assert [t.description for t in result.report.transactions] == [""]
    own = _parse("a.sta", _mt940(":86:order\n", after=f"{balance}:86:statement info\n"))
    assert [t.description for t in own.report.transactions] == ["order"]
    assert own.metadata.status == "ok", own.metadata.quality.gates


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize("line", ["61:2 bar", "61: ref 12345", "62:a", "60F:room 7", "61:x 2"])
def test_mt940_details_line_that_cannot_be_a_tag_is_text(line: str) -> None:
    result = _parse("a.sta", _mt940(f":86:order\n{line}\n"))
    assert [t.description for t in result.report.transactions] == [f"order {line}"]
    assert result.metadata.status == "ok", result.metadata.quality.gates


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize(
    "line",
    ["61:2401030103D7,00NTRF", "61:240103D7,00NTRF", " 61 :240103D7,00NTRF", "61:24O1030103D7,00NTRF", "61:D7,00NTRF",
     "61:RD7,00NTRF", "61:", "61:24010", "61:24O1", "61:24A01",
     "61:240103D", "61:24 01 03 D 7,00", ":61 :2 bar", "62F:C240102EUR90,00",
     "62F:C24", "62F:", "60F:C240101EUR100,00", "62M:EUR90,00"],
)  # fmt: skip
def test_mt940_details_line_that_may_be_an_entry_or_balance_needs_review(line: str) -> None:
    assert "page_checks" in _failed(_needs_review("a.sta", _mt940(f":86:order\n{line}\n")))


@pytest.mark.req("REQ-03")
def test_mt940_blank_details_line_is_read_in_linear_time() -> None:
    started = time.perf_counter()
    result = _parse("a.sta", _mt940(f":86:order\n{' ' * 100_000}x\n"))  # a quadratic scan takes 20 s
    assert result.metadata.status == "ok", result.metadata.quality.gates
    assert time.perf_counter() - started < 3


@pytest.mark.req("REQ-03")
def test_mt940_tag_like_line_outside_details_needs_review() -> None:
    assert "page_checks" in _failed(_needs_review("a.sta", _mt940("61:2 bar\n:86:order\n")))
    assert mt940.read_mt940(_mt940(":86:order\n", after="61:2 bar\n")).pages[0].warnings
