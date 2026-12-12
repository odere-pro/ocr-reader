"""Number and date parsing must round-trip every way banks print them (edge-case tables)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from domain.values import infer_date_format, infer_decimal_mark, parse_amount, parse_date_with

AMOUNTS = [
    Decimal("0.00"),
    Decimal("0.01"),
    Decimal("-0.01"),
    Decimal("7.00"),
    Decimal("999.99"),
    Decimal("-999.99"),
    Decimal("1000.00"),
    Decimal("-12345.67"),
    Decimal("123456.78"),
    Decimal("-9999999.99"),
    Decimal("9999999.99"),
]
STYLES = [(",", ""), (",", " "), (",", "."), (".", ""), (".", ","), (".", "'")]
NEGATIVE_STYLES = ["minus", "unicode", "trailing", "parens"]


def group(whole: str, sep: str) -> str:
    out = []
    while whole:
        out.insert(0, whole[-3:])
        whole = whole[:-3]
    return sep.join(out)


def render(value: Decimal, decimal: str, thousands: str, negative_style: str) -> str:
    whole, _, frac = f"{abs(value):.2f}".partition(".")
    body = group(whole, thousands) + decimal + frac
    if value >= 0:
        return body
    return {"minus": f"-{body}", "unicode": f"\u2212{body}", "trailing": f"{body}-", "parens": f"({body})"}[
        negative_style
    ]


@pytest.mark.req("REQ-08")
@pytest.mark.parametrize("negative_style", NEGATIVE_STYLES)
@pytest.mark.parametrize(("decimal", "thousands"), STYLES)
@pytest.mark.parametrize("value", AMOUNTS)
def test_amount_round_trip(value, decimal, thousands, negative_style):
    text = render(value, decimal, thousands, negative_style)
    assert parse_amount(text, decimal) == value


@pytest.mark.req("REQ-08")
@pytest.mark.parametrize(("decimal", "thousands"), [(",", " "), (".", ",")])
@pytest.mark.parametrize(
    "values",
    [
        [Decimal("1234.50"), Decimal("-99.00"), Decimal("1000000.00")],
        [Decimal("12.34"), Decimal("-5.60"), Decimal("0.99"), Decimal("1234567.89")],
        [Decimal("-9999999.99"), Decimal("1000.00"), Decimal("2000.50"), Decimal("45.00"), Decimal("0.10")],
    ],
)
def test_decimal_mark_inferred_from_column(values, decimal, thousands):
    column = [render(v, decimal, thousands, "minus") for v in values]
    assert infer_decimal_mark(column) == decimal


UNAMBIGUOUS = ["%Y-%m-%d", "%y-%m-%d", "%d.%m.%Y", "%Y%m%d", "%d %b %Y", "%Y/%m/%d"]


@pytest.mark.req("REQ-08")
@pytest.mark.parametrize("fmt", UNAMBIGUOUS)
@pytest.mark.parametrize(
    ("start", "offsets"),
    [
        (date(2001, 1, 1), [0, 1, 2]),
        (date(2026, 1, 1), [0, 5, 10, 20, 31, 40, 59]),
        (date(2049, 12, 1), [0, 3, 6, 9, 12, 15, 18, 21]),
        (date(2024, 2, 20), list(range(0, 15))),
    ],
)
def test_date_column_round_trip(start, offsets, fmt):
    """Leap day inside."""
    dates = [start + timedelta(days=o) for o in offsets]
    column = [d.strftime(fmt) for d in dates]
    chosen = infer_date_format(column)
    assert chosen is not None
    assert [parse_date_with(v, chosen) for v in column] == dates


@pytest.mark.req("REQ-08")
@pytest.mark.parametrize("fmt", ["%d/%m/%Y", "%m/%d/%Y"])
@pytest.mark.parametrize(
    ("start", "n"),
    [(date(2020, 1, 13), 5), (date(2026, 3, 1), 20), (date(2026, 12, 20), 12), (date(2030, 12, 1), 31)],
)
def test_day_month_order_resolved_when_a_day_exceeds_12(start, n, fmt):
    dates = [start + timedelta(days=i) for i in range(n)]
    assert any(d.day > 12 for d in dates)
    column = [d.strftime(fmt) for d in dates]
    chosen = infer_date_format(column)
    assert chosen is not None
    assert [parse_date_with(v, chosen) for v in column] == dates


@pytest.mark.req("REQ-08")
@pytest.mark.parametrize("label", ["Pending", "Ing\u00e5ende saldo", "Opening balance"])
@pytest.mark.parametrize("junk", [0, 1, 2])
@pytest.mark.parametrize("offset", [0, 100, 364])
def test_date_format_survives_leading_junk_rows(junk, offset, label):
    base = date(2026, 1, 1) + timedelta(days=offset)
    dates = [(base + timedelta(days=i)).strftime("%d.%m.%Y") for i in range(30)]
    assert infer_date_format([label] * junk + dates) == "%d.%m.%Y"
