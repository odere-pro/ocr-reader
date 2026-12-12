"""OFX/QFX reader: SGML (v1, unclosed tags) and XML (v2) ``<STMTTRN>`` → rows, no model, golden CSV."""

from __future__ import annotations

import csv
import io

import pytest

from adapters.readers.ofx import GRID_HEADER, read_ofx, sniff

TXNS = [
    ("20260928120000[0:GMT]", "20260927", "-21304.16", "T001", "RÄNTA TESTLÅN", ""),
    ("20260929", "", "150000.00", "T002", "LÖN PROVBOLAGET EXEMPEL AB", "Lön sep"),
    ("20260930000000", "20260930", "-109.00", "T003", "TEST & GRILL DEMO", "Kort 1234"),
]
"""Each row holds: posted date, user date, amount, fitid, name, memo."""
GOLDEN_CSV = """booking_date,value_date,description,amount,currency,balance,reference
2026-09-28,2026-09-27,RÄNTA TESTLÅN,-21304.16,SEK,,T001
2026-09-29,,LÖN PROVBOLAGET EXEMPEL AB Lön sep,150000.00,SEK,,T002
2026-09-30,2026-09-30,TEST & GRILL DEMO Kort 1234,-109.00,SEK,,T003
"""
TRUTH_COLUMNS = ["booking_date", "value_date", "description", "amount", "currency", "balance", "reference"]


def _esc(s: str) -> str:
    return s.replace("&", "&amp;")


def build_sgml(txns=TXNS) -> bytes:
    head = "OFXHEADER:100\nDATA:OFXSGML\nVERSION:102\nSECURITY:NONE\nENCODING:USASCII\nCHARSET:1252\n\n"
    body = ["<OFX>", "<BANKMSGSRSV1><STMTTRNRS><STMTRS>", "<CURDEF>SEK", "<BANKTRANLIST>", "<DTSTART>20260901"]
    for posted, user, amount, fitid, name, memo in txns:
        body.append("<STMTTRN>")
        body.append("<TRNTYPE>DEBIT" if amount.startswith("-") else "<TRNTYPE>CREDIT")
        body.append(f"<DTPOSTED>{posted}")
        if user:
            body.append(f"<DTUSER>{user}")
        body += [f"<TRNAMT>{amount}", f"<FITID>{fitid}", f"<NAME>{_esc(name)}"]
        if memo:
            body.append(f"<MEMO>{memo}")
        body.append("</STMTTRN>")
    body += ["</BANKTRANLIST>", "</STMTRS></STMTTRNRS></BANKMSGSRSV1>", "</OFX>"]
    return (head + "\n".join(body) + "\n").encode("cp1252")


def build_xml(txns=TXNS) -> bytes:
    head = '<?xml version="1.0" encoding="UTF-8"?>\n<?OFX OFXHEADER="200" VERSION="220" SECURITY="NONE"?>\n'
    body = ["<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><CURDEF>SEK</CURDEF><BANKTRANLIST>"]
    for posted, user, amount, fitid, name, memo in txns:
        body.append(f"<STMTTRN><TRNTYPE>X</TRNTYPE><DTPOSTED>{posted}</DTPOSTED>")
        if user:
            body.append(f"<DTUSER>{user}</DTUSER>")
        body.append(f"<TRNAMT>{amount}</TRNAMT><FITID>{fitid}</FITID><NAME>{_esc(name)}</NAME>")
        if memo:
            body.append(f"<MEMO>{memo}</MEMO>")
        body.append("</STMTTRN>")
    body.append("</BANKTRANLIST></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>")
    return (head + "\n".join(body)).encode("utf-8")


def _to_truth_csv(grid: list[list[str]]) -> str:
    header, rows = grid[0], grid[1:]
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(TRUTH_COLUMNS)
    for row in rows:
        d = dict(zip(header, row, strict=True))
        w.writerow([d["Date"], d["Value date"], d["Description"], d["Amount"], d["Currency"], "", d["Bank reference"]])
    return out.getvalue()


@pytest.mark.req("REQ-03")
def test_sniff_true() -> None:
    assert sniff(build_sgml())
    assert sniff(build_xml())
    assert sniff(b"\xef\xbb\xbf  \n<ofx><BANKMSGSRSV1/></ofx>")
    assert sniff("OFXHEADER:100\nDATA:OFXSGML".encode("utf-16"))


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize(
    "data",
    [b"", b"%PDF-1.7 <OFX>", b"a,b,c\n1,2,3\n", b"<html><body><table></table></body></html>", b"\x89PNG\r\n\x1a\n"],
)
def test_sniff_false(data: bytes) -> None:
    assert not sniff(data)


@pytest.mark.req("REQ-03")
def test_sniff_ignores_ofx_far_into_file() -> None:
    assert not sniff(b"x" * 3000 + b"<OFX>")


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize("build", [build_sgml, build_xml], ids=["sgml", "xml"])
def test_read_matches_golden_csv(build) -> None:
    grid = read_ofx(build())
    assert grid[0] == GRID_HEADER
    assert len(grid) == 1 + len(TXNS)
    assert _to_truth_csv(grid) == GOLDEN_CSV


@pytest.mark.req("REQ-03")
def test_sgml_and_xml_agree() -> None:
    assert read_ofx(build_sgml()) == read_ofx(build_xml())


@pytest.mark.req("REQ-03")
def test_currency_override_and_no_transactions() -> None:
    """A CURRENCY aggregate inside a transaction overrides CURDEF for that row only."""
    sgml = build_sgml().replace(b"<TRNAMT>-109.00", b"<CURRENCY><CURRATE>1<CURSYM>EUR\n<TRNAMT>-109.00")
    grid = read_ofx(sgml)
    assert [r[GRID_HEADER.index("Currency")] for r in grid[1:]] == ["SEK", "SEK", "EUR"]
    assert read_ofx(b"<OFX><CURDEF>SEK</CURDEF></OFX>") == [GRID_HEADER]


@pytest.mark.req("REQ-13")
def test_malformed_input_never_raises() -> None:
    """The reader keeps the row, so the file needs review."""
    [header, row] = read_ofx(b"<OFX><STMTTRN><DTPOSTED>x<TRNAMT></STMTTRN></OFX>")
    assert header == GRID_HEADER
    assert row[0].endswith("unreadable: x")
