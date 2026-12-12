"""One refused skip pattern leaves a drafted recipe usable but never clean; a stored recipe is still refused whole."""

from __future__ import annotations

import csv
import io

import pytest
from pydantic import ValidationError

from adapters.recipes import MemoryRecipeStore
from application.agents import DraftInput, draft_recipe
from domain.recipe import Recipe

from .test_use_case import GOOD_RECIPE, ODD_HEADER, ROWS, FakeLLM, odd_csv, req, service

UNSAFE = r"(a+)+$"
HANDELSBANKEN = ("Svenska Handelsbanken AB (publ)", "Kontoutdrag", "BIC HANDSESS")


def _draft(patterns: list[str]) -> Recipe | None:
    answer = GOOD_RECIPE | {"skip_patterns": patterns}
    draft = DraftInput(kind="csv", header=ODD_HEADER, rows=[["2026-09-28", "x", "1,00", "2,00"]])
    recipe, action, _ = draft_recipe(FakeLLM([answer]), "m", draft)
    assert action.outcome.startswith("drafted")
    return recipe


@pytest.mark.req("REQ-07")
@pytest.mark.parametrize("refused", [UNSAFE, "(unclosed", "x" * 200, r"^(?!\d{4})"])
def test_a_drafted_recipe_keeps_the_patterns_that_are_not_refused(refused):
    recipe = _draft([r"^summa\b", refused, r"^saldo\b"])
    assert recipe is not None
    assert recipe.skip_patterns == [r"^summa\b", r"^saldo\b"]
    assert len(recipe.columns) == len(ODD_HEADER)


@pytest.mark.req("REQ-07")
def test_the_draft_action_names_the_refused_pattern():
    answer = GOOD_RECIPE | {"skip_patterns": [UNSAFE]}
    draft = DraftInput(kind="csv", header=ODD_HEADER, rows=[["2026-09-28", "x", "1,00", "2,00"]])
    _, action, _ = draft_recipe(FakeLLM([answer]), "m", draft)
    assert UNSAFE in action.outcome


@pytest.mark.req("REQ-07")
def test_a_stored_recipe_with_a_refused_pattern_is_refused_whole():
    recipe = _draft([r"^summa\b"])
    assert recipe is not None
    with pytest.raises(ValidationError, match="skip pattern"):
        Recipe.model_validate(recipe.model_dump() | {"skip_patterns": [r"^summa\b", UNSAFE]})


@pytest.mark.req("REQ-07")
def test_a_result_without_a_refused_pattern_needs_review_and_is_not_learned():
    """Every balance proves here, and still: rows the model wanted skipped may be in the result."""
    recipes = MemoryRecipeStore()
    svc, _, _ = service(llm=FakeLLM([GOOD_RECIPE | {"skip_patterns": [UNSAFE]}]), recipes=recipes)
    result = svc.parse(req("odd.csv", odd_csv(preamble=HANDELSBANKEN)))
    quality = result.metadata.quality
    assert result.metadata.status == "needs_review"
    assert not quality.straight_through
    assert [g.name for g in quality.gates if not g.passed] == ["skip_patterns"]
    assert len(result.report.transactions) == len(ROWS)
    assert not result.metadata.recipe.saved
    assert not recipes.list()


@pytest.mark.req("REQ-07")
def test_the_refused_pattern_goes_back_to_the_model_and_a_revision_can_fix_it():
    good = GOOD_RECIPE | {"skip_patterns": [r"^summa\b"]}
    llm = FakeLLM([GOOD_RECIPE | {"skip_patterns": [UNSAFE]}, good])
    recipes = MemoryRecipeStore()
    svc, _, _ = service(llm=llm, recipes=recipes)
    result = svc.parse(req("odd.csv", odd_csv(preamble=HANDELSBANKEN)))
    assert result.metadata.status == "ok"
    assert result.metadata.recipe.saved
    assert "skip pattern" in llm.calls[1]["prompt"]
    assert result.metadata.recipe.revisions == 1
    assert [r.skip_patterns for r, _, _ in recipes.list()] == [[r"^summa\b"]]


@pytest.mark.req("REQ-11")
def test_a_dated_summary_line_the_refused_pattern_should_skip_is_never_ok():
    header = ["Dag", "Vad", "Kronor"]
    rows = [["2026-09-28", "Kaffe", "-30,00"], ["2026-09-29", "Lunch", "-90,00"], ["2026-09-30", "Utg.", "500,00"]]
    buf = io.StringIO()
    csv.writer(buf, delimiter=";").writerows([header, *rows])
    answer = GOOD_RECIPE | {"targets": ["booking_date", "description", "amount"], "skip_patterns": [r"(Utg\.|\w+)+$"]}
    svc, _, _ = service(llm=FakeLLM([answer]))
    result = svc.parse(req("odd.csv", buf.getvalue().encode()))
    assert result.metadata.status == "needs_review"
    assert any(x.startswith("skip_patterns:") for x in result.metadata.quality.review_reasons)
