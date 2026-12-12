"""Bank file amounts keep their own decimals: none is cut off, and three are never read as a thousands group."""

from __future__ import annotations

from decimal import Decimal

import pytest

from adapters.readers.mt940 import read_mt940

from .test_bank_file_report import _parse
from .test_camt053 import build_camt053
from .test_ofx import TXNS, build_sgml

THREE = ["5.125", "10.000", "3.500"]
OFX_THREE = build_sgml([(t[0], t[1], a, *t[3:]) for t, a in zip(TXNS, THREE, strict=True)])
CAMT_THREE = (
    build_camt053().replace(b">1500.00<", b">5.125<").replace(b">249.50<", b">10.000<", 1).replace(b"249.50", b"3.500")
)
MT_THREE = (
    b":20:A\n:25:ACC\n:60F:C240101KWD0,\n:61:240102C5,125NTRF\n:61:240103D10,000NTRF\n:61:240104C3,500NTRF\n"
    b":62F:D240104KWD1,375\n"
)


@pytest.mark.req("REQ-08")
@pytest.mark.parametrize(
    ("text", "shown"),
    [("12,3456", "12.3456"), ("5,125", "5.1250"), ("5,120", "5.12"), ("5,1", "5.10"), ("5,", "5.00")],
)
def test_mt940_keeps_two_decimals_or_the_real_ones(text: str, shown: str) -> None:
    doc = read_mt940(f":20:A\n:25:B\n:60F:C240101EUR1,00\n:61:240102D{text}NTRF\n".encode())
    assert doc.tables[0].rows[1][3] == f"-{shown}"


@pytest.mark.req("REQ-08")
@pytest.mark.parametrize(
    ("name", "data"), [("a.ofx", OFX_THREE), ("a.xml", CAMT_THREE), ("a.sta", MT_THREE)], ids=["ofx", "camt", "mt940"]
)
def test_three_decimals_are_not_thousands(name: str, data: bytes) -> None:
    amounts = [abs(t.amount) for t in _parse(name, data).report.transactions]
    assert [a - Decimal(v) for a, v in zip(amounts, THREE, strict=True)] == pytest.approx([0, 0, 0], abs=0.01)
