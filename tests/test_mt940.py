# pii-scan: synthetic
"""MT940 reader: zero-LLM parse of :60F: / :61: / :86: / :62F: blocks into a SourceTable."""

from __future__ import annotations

import csv
import io

import pytest

from adapters.readers.mt940 import read_mt940, sniff

MT940 = (
    "{1:F01BANKSESXAXXX0000000000}{2:O9400000000000BANKSESXAXXXX00000000000000000000N}{4:\r\n"
    ":20:STMT0001\r\n"
    ":25:SE3550000000054910000003\r\n"
    ":28C:00001/001\r\n"
    ":60F:C240101SEK1000,00\r\n"
    ":61:2401021231D250,50NTRFNONREF//BANKREF1\r\n"
    ":86:ICA KVANTUM SOLLENTUNA\r\n"
    "CARD PURCHASE 2024-01-01\r\n"
    ":61:2312310102C2000,00NTRFNONREF\r\n"
    ":86:SALARY ACME AB\r\n"
    ":61:2401040103RD100,00NTRFNONREF\r\n"
    ":86:REVERSAL OF CARD PURCHASE\r\n"
    ":61:2401030105RC49,50NTRFNONREF\r\n"
    ":86:REVERSAL OF DEPOSIT\r\n"
    ":62F:C240105SEK2800,00\r\n"
    "-}"
)

GOLDEN = (
    "Date,Value date,Description,Amount,Balance,Reference,Bank reference\r\n"
    ",,Opening balance,,1000.00,,\r\n"
    "2023-12-31,2024-01-02,ICA KVANTUM SOLLENTUNA CARD PURCHASE 2024-01-01,-250.50,,,BANKREF1\r\n"
    "2024-01-02,2023-12-31,SALARY ACME AB,2000.00,,,\r\n"
    "2024-01-03,2024-01-04,REVERSAL OF CARD PURCHASE,100.00,,,\r\n"
    "2024-01-05,2024-01-03,REVERSAL OF DEPOSIT,-49.50,,,\r\n"
    ",,Closing balance,,2800.00,,\r\n"
)


def _entries(table):
    """Transaction rows only: the printed opening / closing balance lines carry no date."""
    return [r for r in table.rows if r[0]]


def _table(data: bytes):
    doc = read_mt940(data)
    assert len(doc.pages) == 1
    assert len(doc.pages[0].tables) == 1
    return doc.pages[0], doc.pages[0].tables[0]


@pytest.mark.req("REQ-03")
def test_sniff_true_and_false():
    """No balance / entry tags. Not at line start."""
    assert sniff(MT940.encode())
    assert sniff(b"\xef\xbb\xbf" + MT940.encode())
    assert sniff(b"\n:20:X\n:25:Y\n:60F:C240101EUR1,00\n:61:2401021231D1,00NTRF\n")
    assert not sniff(b"Date;Amount\n2024-01-01;5\n")
    assert not sniff(b":20:X\n:25:Y\n")
    assert not sniff(b"%PDF-1.7 :20: :25: :60F: :61:")
    assert not sniff(b"")


@pytest.mark.req("REQ-03")
def test_read_debit_credit_reversal_and_multiline_86():
    """D, C, RD (credit back), RC (debit back). Multi-line :86: joined."""
    page, table = _table(MT940.encode())
    assert table.header == ["Date", "Value date", "Description", "Amount", "Balance", "Reference", "Bank reference"]
    amounts = [r[3] for r in _entries(table)]
    assert amounts == ["-250.50", "2000.00", "100.00", "-49.50"]
    assert _entries(table)[0][2] == "ICA KVANTUM SOLLENTUNA CARD PURCHASE 2024-01-01"
    assert "SE3550000000054910000003" in page.text
    assert not page.warnings
    assert page.method == "text"


@pytest.mark.req("REQ-03")
def test_golden_csv():
    _, table = _table(MT940.encode())
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(table.header)
    w.writerows(table.rows)
    assert out.getvalue() == GOLDEN


@pytest.mark.req("REQ-03")
def test_closing_balance_mismatch_warns():
    bad = MT940.replace(":62F:C240105SEK2800,00", ":62F:C240105SEK2900,00")
    page, _ = _table(bad.encode())
    assert any("closing balance" in w for w in page.warnings)


@pytest.mark.req("REQ-03")
def test_debit_opening_balance_and_two_statements():
    two = (
        ":20:A\n:25:ACC\n:60F:D240101EUR10,00\n:61:240102D5,00NTRF\n:86:ONE\n:62F:D240102EUR15,00\n"
        ":20:B\n:25:ACC\n:60F:D240102EUR15,00\n:61:240103C20,00NTRF\n:86:TWO\n:62F:C240103EUR5,00\n"
    )
    doc = read_mt940(two.encode())
    assert len(doc.pages) == 2
    t1, t2 = doc.pages[0].tables[0], doc.pages[1].tables[0]
    assert t1.rows == [
        ["", "", "Opening balance", "", "-10.00", "", ""],
        ["2024-01-02", "2024-01-02", "ONE", "-5.00", "", "", ""],
        ["", "", "Closing balance", "", "-15.00", "", ""],
    ]
    assert t2.rows == [
        ["", "", "Opening balance", "", "-15.00", "", ""],
        ["2024-01-03", "2024-01-03", "TWO", "20.00", "", "", ""],
        ["", "", "Closing balance", "", "5.00", "", ""],
    ]
    assert not doc.pages[0].warnings
    assert not doc.pages[1].warnings
