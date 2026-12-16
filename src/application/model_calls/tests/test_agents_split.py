from pathlib import Path

import pytest

import application as application
from application.model_calls import agents

APP = Path(application.__file__).parent
CAP = 350


@pytest.mark.req("REQ-28")
def test_modules_stay_under_line_cap():
    for name in ("agents", "untrusted", "bank_id", "stage_transform"):
        lines = len(next(APP.rglob(f"{name}.py")).read_text().splitlines())
        assert lines <= CAP, f"{name}.py has {lines} lines"


@pytest.mark.req("REQ-28")
def test_old_import_paths_still_work():
    from application.model_calls import bank_id, untrusted

    for name in ("fence_text", "fenced", "_mask_numbers", "_mask_sample_cell", "_mask_header_text", "_CONTROL_RE",
                 "BANK_ID_SYSTEM", "BANK_SCHEMA", "MAX_HEADER_CHARS", "identify_bank", "_norm", "_clean_name",
                 "draft_recipe", "recipe_schema", "mapping_prompt", "MAPPING_SYSTEM"):  # fmt: skip
        assert hasattr(agents, name), name
    assert agents.fence_text is untrusted.fence_text
    assert agents.identify_bank is bank_id.identify_bank
    assert untrusted.mask_numbers is agents._mask_numbers
    assert untrusted.mask_sample_cell is agents._mask_sample_cell


@pytest.mark.req("REQ-28")
def test_draft_recipe_takes_a_draft_input():
    import inspect

    assert list(inspect.signature(agents.draft_recipe).parameters) == [
        "llm",
        "model",
        "draft",
        "log",
        "on_call",
        "clock",
    ]
    d = agents.DraftInput(kind="csv", header=["a"], rows=[["1"]])
    assert d.preamble == ""
    assert d.bank is None
    assert d.errors is None
