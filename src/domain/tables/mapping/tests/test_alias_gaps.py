from __future__ import annotations

import pytest

from domain.tables.mapping import alias_gaps


@pytest.mark.req("REQ-07")
@pytest.mark.parametrize(
    ("header", "gaps"),
    [
        (["booking_date", "amount"], ["no description column"]),
        (["Datum", "Belopp", "Saldo"], ["no description column"]),
        (["booking_date", "Zqx", "amount"], []),
        (["booking_date", "", "amount"], []),
        (["Datum", "Text", "Belopp"], []),
    ],
)
def test_alias_gaps_name_a_missing_field_only_when_every_column_is_known(header: list[str], gaps: list[str]):
    assert alias_gaps(header) == gaps
