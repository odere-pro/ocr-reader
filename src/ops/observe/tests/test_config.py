from __future__ import annotations

import pytest

from ops.observe import ObserveConfig, ObserveError, codes
from ops.observe.config import DEFAULT_FIELDS

pytestmark = pytest.mark.req("REQ-24")


def test_an_empty_mapping_gives_the_default_fields() -> None:
    assert ObserveConfig.from_mapping({}).fields == DEFAULT_FIELDS


def test_a_mapping_sets_the_field_list() -> None:
    assert ObserveConfig.from_mapping({"fields": ["run_id", "rows"]}).fields == frozenset({"run_id", "rows"})


@pytest.mark.parametrize(
    "given",
    [{"fields": "run_id"}, {"fields": []}, {"fields": ["Run Id"]}, {"fields": [3]}, {"fields": ["payee"]}, {"x": 1}],
)
def test_a_bad_value_is_a_configuration_error(given: dict) -> None:
    with pytest.raises(ObserveError) as caught:
        ObserveConfig.from_mapping(given)
    assert caught.value.code == codes.BAD_CONFIG
