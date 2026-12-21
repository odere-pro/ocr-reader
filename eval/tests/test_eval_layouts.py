from __future__ import annotations

import hashlib

import pytest
from devkit_evals.cases import Case, load_cases

from evaltask.task import ROOT

CASES = load_cases(ROOT / "eval").cases
STANDARD = "standard-"


def _truth_hash(case: Case) -> str | None:
    truth = case.expected.get("truth")
    return hashlib.sha256((ROOT / str(truth)).read_bytes()).hexdigest() if truth else None


def _standard() -> set[str]:
    return {str(c.input["layout"]) for c in CASES if str(c.input["layout"]).startswith(STANDARD)}


def _split(split: str) -> list[Case]:
    return [c for c in CASES if c.split == split]


@pytest.mark.req("REQ-30")
def test_every_case_names_its_layout() -> None:
    assert [c.id for c in CASES if not c.input.get("layout")] == []


@pytest.mark.req("REQ-30")
def test_no_bank_layout_is_in_both_splits() -> None:
    test_layouts = {c.input["layout"] for c in _split("test")} - _standard()
    assert sorted({c.id for c in _split("dev") if c.input["layout"] in test_layouts}) == []


@pytest.mark.req("REQ-30")
def test_no_document_of_a_held_out_model_case_is_in_dev() -> None:
    held = {_truth_hash(c) for c in _split("test") if "model" in c.tags}
    assert sorted(c.id for c in _split("dev") if _truth_hash(c) in held) == []


@pytest.mark.req("REQ-30")
def test_the_held_out_model_cases_are_four_documents() -> None:
    held = [c for c in _split("test") if "model" in c.tags]
    assert len({_truth_hash(c) for c in held}) == len(held) == 4


@pytest.mark.req("REQ-30")
def test_only_the_standard_formats_skip_the_layout_rule() -> None:
    assert _standard() == {"standard-camt053", "standard-ofx", "standard-mt940"}
