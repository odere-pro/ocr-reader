# pii-scan: synthetic
"""CAMT.053 reader: sniffing, signed amounts (credit / debit / reversal), golden CSV. Fixture is built here."""

from __future__ import annotations

import csv
import io

import pytest

from adapters.readers import camt053

NS = "urn:iso:std:iso:20022:tech:xsd:camt.053.001.02"


def _ntry(amt: str, cd: str, bk: str, val: str, info: str, *, rvsl: bool = False, party: str | None = None) -> str:
    party_xml = f"<RltdPties><Cdtr><Nm>{party}</Nm></Cdtr></RltdPties>" if party else ""
    return (
        f'<Ntry><NtryRef>REF-{info[:3]}</NtryRef><Amt Ccy="SEK">{amt}</Amt><CdtDbtInd>{cd}</CdtDbtInd>'
        f"{'<RvslInd>true</RvslInd>' if rvsl else ''}<Sts>BOOK</Sts>"
        f"<BookgDt><Dt>{bk}</Dt></BookgDt><ValDt><Dt>{val}</Dt></ValDt>"
        f"<NtryDtls><TxDtls>{party_xml}<RmtInf><Ustrd>{info}</Ustrd></RmtInf></TxDtls></NtryDtls></Ntry>"
    )


def build_camt053() -> bytes:
    entries = [
        _ntry("1500.00", "CRDT", "2024-03-01", "2024-03-01", "Salary March", party="ACME AB"),
        _ntry("249.50", "DBIT", "2024-03-02", "2024-03-04", "ICA KVANTUM SOLLENTUNA"),
        _ntry("249.50", "CRDT", "2024-03-05", "2024-03-05", "Refund ICA", rvsl=True),
    ]
    xml = (
        f'<?xml version="1.0" encoding="UTF-8"?><Document xmlns="{NS}">'
        "<BkToCstmrStmt><GrpHdr><MsgId>M1</MsgId></GrpHdr>"
        f"<Stmt><Id>S1</Id><Acct><Id><IBAN>SE4550000000058398257466</IBAN></Id></Acct>{''.join(entries)}</Stmt>"
        "</BkToCstmrStmt></Document>"
    )
    return xml.encode()


GOLDEN = """Date,Value date,Description,Amount,Currency,Reference,Balance,Bank reference
2024-03-01,2024-03-01,ACME AB Salary March,1500.00,SEK,REF-Sal,,
2024-03-02,2024-03-04,ICA KVANTUM SOLLENTUNA,-249.50,SEK,REF-ICA,,
2024-03-05,2024-03-05,Refund ICA,249.50,SEK,REF-Ref,,
"""


@pytest.mark.req("REQ-03")
def test_sniff_true_for_camt053_with_bom_and_whitespace() -> None:
    assert camt053.sniff(build_camt053())
    assert camt053.sniff(b"\xef\xbb\xbf\n  " + build_camt053())


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize(
    "data",
    [b"", b"date;amount\n2024-01-01;1\n", b"<html><table></table></html>", b'<Document xmlns="urn:other"/>'],
)
def test_sniff_false_for_other_content(data: bytes) -> None:
    assert not camt053.sniff(data)


@pytest.mark.req("REQ-03")
def test_read_signs_credit_debit_reversal() -> None:
    grid = camt053.read_camt053(build_camt053())
    assert grid[0] == [
        "Date",
        "Value date",
        "Description",
        "Amount",
        "Currency",
        "Reference",
        "Balance",
        "Bank reference",
    ]
    assert [r[3] for r in grid[1:]] == ["1500.00", "-249.50", "249.50"]


@pytest.mark.req("REQ-03")
def test_read_matches_golden_csv() -> None:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows(camt053.read_camt053(build_camt053()))
    assert buf.getvalue() == GOLDEN


@pytest.mark.req("REQ-25")
def test_rejects_malformed_and_hostile_xml() -> None:
    with pytest.raises(ValueError, match=r"not a readable CAMT\.053"):
        camt053.read_camt053(b"<Document><Ntry>")
    bomb = b'<?xml version="1.0"?><!DOCTYPE d [<!ENTITY a "x">]><Document>&a;</Document>'
    with pytest.raises(ValueError, match=r"not a readable CAMT\.053"):
        camt053.read_camt053(bomb)


def _utf16(data: bytes, order: str) -> bytes:
    text = data.decode().replace('encoding="UTF-8"', 'encoding="UTF-16"')
    bom = b"\xff\xfe" if order == "le" else b"\xfe\xff"
    return bom + text.encode(f"utf-16-{order}")


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize("order", ["le", "be"])
def test_utf16_camt053_sniffs_and_reads_like_utf8(order: str) -> None:
    data = _utf16(build_camt053(), order)
    assert camt053.sniff(data)
    assert camt053.sniff(data[:2] + "\n  ".encode(f"utf-16-{order}") + data[2:])
    assert camt053.read_camt053(data) == camt053.read_camt053(build_camt053())


def _bal(code: str, amt: str, cd: str) -> str:
    return (
        f'<Bal><Tp><CdOrPrtry><Cd>{code}</Cd></CdOrPrtry></Tp><Amt Ccy="SEK">{amt}</Amt>'
        f"<CdtDbtInd>{cd}</CdtDbtInd><Dt><Dt>2024-03-01</Dt></Dt></Bal>"
    )


def _doc(*stmts: str) -> bytes:
    body = "".join(f"<Stmt><Id>S{i}</Id>{s}</Stmt>" for i, s in enumerate(stmts, start=1))
    return f'<Document xmlns="{NS}"><BkToCstmrStmt>{body}</BkToCstmrStmt></Document>'.encode()


@pytest.mark.req("REQ-03")
def test_reversal_sign_follows_cdtdbtind_only() -> None:
    data = _doc(
        _ntry("100.00", "CRDT", "2024-03-01", "2024-03-01", "Card refund", rvsl=True)
        + _ntry("40.00", "DBIT", "2024-03-02", "2024-03-02", "Card charge back", rvsl=True)
        + _ntry("5.00", "DBIT", "2024-03-03", "2024-03-03", "Plain debit")
    )
    assert [r[3] for r in camt053.read_camt053(data)[1:]] == ["100.00", "-40.00", "-5.00"]


@pytest.mark.req("REQ-03")
def test_balance_rows_frame_entries() -> None:
    data = _doc(
        _bal("CLBD", "1600.00", "CRDT")
        + _bal("OPBD", "100.00", "CRDT")
        + _ntry("1500.00", "CRDT", "2024-03-01", "2024-03-01", "Salary")
    )
    grid = camt053.read_camt053(data)
    assert grid[1] == ["", "", "Opening balance", "", "", "", "100.00", ""]
    assert grid[2][3] == "1500.00"
    assert grid[3] == ["", "", "Closing balance", "", "", "", "1600.00", ""]


@pytest.mark.req("REQ-03")
def test_overdrawn_balance_is_negative_and_prcd_is_opening_fallback() -> None:
    data = _doc(
        _bal("PRCD", "20.00", "DBIT")
        + _bal("CLBD", "30.00", "DBIT")
        + _ntry("10.00", "DBIT", "2024-03-01", "2024-03-01", "Fee")
    )
    grid = camt053.read_camt053(data)
    assert grid[1][6] == "-20.00"
    assert grid[-1][6] == "-30.00"


@pytest.mark.req("REQ-10")
def test_statements_are_split_per_stmt() -> None:
    one = _bal("OPBD", "0.00", "CRDT") + _ntry("1.00", "CRDT", "2024-03-01", "2024-03-01", "A1")
    two = _bal("OPBD", "9.00", "CRDT") + _ntry("2.00", "DBIT", "2024-03-02", "2024-03-02", "B1")
    grids = camt053.read_camt053_statements(_doc(one, two))
    assert len(grids) == 2
    assert [r[2] for r in grids[0][1:]] == ["Opening balance", "A1"]
    assert [r[2] for r in grids[1][1:]] == ["Opening balance", "B1"]
    flat = camt053.read_camt053(_doc(one, two))
    assert [r[2] for r in flat[1:]] == ["A1", "B1"]


@pytest.mark.req("REQ-10")
def test_reader_gives_one_page_per_statement_with_balances() -> None:
    from adapters.readers import FileReader

    one = (
        _bal("OPBD", "0.00", "CRDT")
        + _ntry("1.00", "CRDT", "2024-03-01", "2024-03-01", "A1")
        + _bal("CLBD", "1.00", "CRDT")
    )
    two = (
        _bal("OPBD", "9.00", "CRDT")
        + _ntry("2.00", "DBIT", "2024-03-02", "2024-03-02", "B1")
        + _bal("CLBD", "7.00", "CRDT")
    )
    result = FileReader().read(_doc(one, two), "camt.xml")
    assert result.pages == 2
    assert len(result.document.tables) == 2
    balances = [[r[6] for r in t.rows if r[2].endswith("balance")] for t in result.document.tables]
    assert balances == [["0.00", "1.00"], ["9.00", "7.00"]]
