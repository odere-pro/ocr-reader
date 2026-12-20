from __future__ import annotations

import pytest

from adapters.banks.toml_registry import TomlBankRegistry
from application.ports import BankRegistry
from application.ports.fakes import FakeBankRegistry

pytestmark = pytest.mark.req("REQ-28")

CONTRACTS = ("BankRegistry",)


@pytest.fixture(params=["fake", "real"])
def banks(request: pytest.FixtureRequest) -> BankRegistry:
    real = TomlBankRegistry()
    return FakeBankRegistry(real.rules()[:1]) if request.param == "fake" else real


def test_each_rule_is_found_by_its_name(banks: BankRegistry) -> None:
    rules = banks.rules()
    assert rules
    assert all(banks.get(rule.name) == rule for rule in rules)
    assert banks.get("no-such-bank") is None
