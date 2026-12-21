from __future__ import annotations

import asyncio
import csv
import io
from pathlib import Path

import pytest
from devkit_evals.calls import Traced
from devkit_evals.cases import Case
from devkit_evals.selection import Selection

from domain.kernel.errors import ModelCallFailed
from evaltask.task import REPLAY, ROOT, ScriptedModel, config_for, run_parse

FIXTURES = "tests/fixtures/eval"


def _case(case_id: str, tags: tuple[str, ...], **inputs: str) -> Case:
    return Case(id=case_id, tags=tags, split="dev", expected={}, input=dict(inputs))


def _run(case: Case, model: str = REPLAY) -> Traced:
    result = asyncio.run(run_parse(case, Selection(None, (model,))))
    assert isinstance(result, Traced)
    return result


def _truth(path: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO((ROOT / path).read_text(encoding="utf-8"))))


@pytest.mark.req("REQ-03")
def test_a_camt053_file_parses_with_no_model_call() -> None:
    result = _run(_case("camt", ("camt053", "no_model"), file=f"{FIXTURES}/camt053.xml"))
    out = result.output
    assert isinstance(out, dict)
    assert out["status"] == "ok"
    assert out["calls"] == 0
    assert out["review_reasons"] == []
    assert out["rows"] == _truth(f"{FIXTURES}/camt053.xml.truth.csv")
    assert result.calls == ()


@pytest.mark.req("REQ-07")
def test_the_second_file_of_a_learned_layout_needs_no_model_call() -> None:
    case = _case(
        "recipe",
        ("csv", "model", "recipe"),
        file=f"{FIXTURES}/umsaetze_1.csv",
        answers=f"{FIXTURES}/umsaetze_1.csv.answers.json",
        second_file=f"{FIXTURES}/umsaetze_2.csv",
    )
    result = _run(case)
    out = result.output
    assert isinstance(out, dict)
    assert out["calls"] == 1
    assert out["second"]["calls"] == 0
    assert out["second"]["rows"] == _truth(f"{FIXTURES}/umsaetze_2.csv.truth.csv")
    assert [c.model for c in result.calls] == [REPLAY]


@pytest.mark.req("REQ-13")
def test_an_encrypted_pdf_gives_its_error_code() -> None:
    out = _run(_case("protected", ("pdf", "no_model"), file="tests/corpus/protected.pdf")).output
    assert isinstance(out, dict)
    assert out["status"] == "failed"
    assert out["error_code"] == "encrypted_file"
    assert out["rows"] == []


@pytest.mark.req("REQ-05")
def test_a_photo_replays_its_cassette_and_counts_the_tokens() -> None:
    case = _case(
        "photo", ("image", "model"), file="tests/corpus/photo_800px.jpg", cassette="tests/cassettes/photo_800px.jpg"
    )
    result = _run(case)
    out = result.output
    assert isinstance(out, dict)
    assert out["calls"] >= 1
    assert len(out["rows"]) == len(_truth("tests/corpus/photo_800px.jpg.truth.csv"))
    assert len(result.calls) == 1
    assert out["status"] == "needs_review"
    assert any(r.startswith("model_text_verified") for r in out["review_reasons"])


@pytest.mark.req("REQ-27")
def test_a_model_name_builds_a_real_local_config(tmp_path: Path) -> None:
    config = config_for("qwen3.5:latest", tmp_path)
    assert config.model == "qwen3.5:latest"
    assert config.recipes_dir == tmp_path / "recipes"
    assert config.record_runs is False
    assert config.offline_guard is True


@pytest.mark.req("REQ-25")
def test_the_scripted_model_answers_in_order_then_fails() -> None:
    model = ScriptedModel([{"a": 1}])
    assert model.complete_json(model="m", system="s", prompt="p", schema={}) == {"a": 1}
    with pytest.raises(ModelCallFailed):
        model.complete_json(model="m", system="s", prompt="p", schema={})


@pytest.mark.req("REQ-13")
@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("empty.csv", "empty_file"),
        ("encrypted.pdf", "encrypted_file"),
        ("truncated.png", "unsupported_file"),
        ("csv_named.pdf", "no_table_found"),
    ],
)
def test_a_bad_file_fails_with_its_code_and_no_model_call(name: str, code: str) -> None:
    out = _run(_case(name, ("no_model",), file=f"{FIXTURES}/{name}")).output
    assert isinstance(out, dict)
    assert (out["status"], out["error_code"], out["rows"], out["calls"]) == ("failed", code, [], 0)


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize(
    "name", ["held_out_camt053.xml", "held_out_statement.ofx", "held_out_statement.sta", "camt053_named.csv"]
)
def test_a_structured_file_gives_its_truth_with_no_model_call(name: str) -> None:
    out = _run(_case(name, ("no_model",), file=f"{FIXTURES}/{name}")).output
    assert isinstance(out, dict)
    assert (out["status"], out["calls"]) == ("ok", 0)
    assert out["rows"] == _truth(f"{FIXTURES}/{name}.truth.csv")
