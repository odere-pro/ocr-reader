"""``checked_options``: interface arguments become ``ParseOptions``; bad values are refused before a run starts."""

from __future__ import annotations

from typing import Any

import pytest

from application.parse_options import checked_options
from application.ports import ParseOptions
from domain.errors import InvalidRequest


@pytest.mark.req("REQ-16")
def test_none_keeps_every_default():
    assert checked_options(default_currency=None, timeout_s=None, pages=None) == ParseOptions()


@pytest.mark.req("REQ-16")
def test_values_are_mapped():
    given: dict[str, Any] = {"day_first": False, "default_currency": "SEK", "timeout_s": 0.5, "use_cache": True}
    options = checked_options(**given)
    assert options.model_dump(include=set(given)) == given


@pytest.mark.req("REQ-16")
@pytest.mark.parametrize("currency", ["sek", "SE", "SEKK", "S3K", "", "SEK\n", "ÅÄÖ"])
def test_bad_currency_is_refused(currency: str):
    with pytest.raises(InvalidRequest, match="default_currency"):
        checked_options(default_currency=currency)


@pytest.mark.req("REQ-16")
@pytest.mark.parametrize("timeout_s", [0.0, -1.0, float("nan"), float("inf")])
def test_bad_timeout_is_refused(timeout_s: float):
    with pytest.raises(InvalidRequest, match="timeout_s"):
        checked_options(timeout_s=timeout_s)


@pytest.mark.req("REQ-16")
def test_a_value_of_the_wrong_type_is_an_invalid_request():
    with pytest.raises(InvalidRequest, match="day_first"):
        checked_options(day_first="maybe")
