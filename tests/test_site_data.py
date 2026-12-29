from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
import site_evals
import site_export
import site_interfaces

ROOT = Path(__file__).resolve().parent.parent
RENDERED = site_export.rendered()


def written(name: str) -> Any:
    return json.loads((site_export.DATA / name).read_text(encoding="utf-8"))


def eval_folder(tmp_path: Path, old: str, new: str) -> Path:
    (tmp_path / "eval").mkdir()
    for name in ("RESULTS.md", "cases.yaml"):
        text = (ROOT / "eval" / name).read_text(encoding="utf-8")
        (tmp_path / "eval" / name).write_text(text.replace(old, new), encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("name", sorted(RENDERED))
@pytest.mark.req("REQ-36")
def test_each_site_fact_file_is_what_the_code_gives(name: str):
    message = f"site/data/{name} is old: run make dev site-data"
    assert (site_export.DATA / name).read_text(encoding="utf-8") == RENDERED[name], message


@pytest.mark.req("REQ-36")
def test_each_documented_call_gives_a_status_code_that_the_api_uses():
    codes = {row["http"] for row in written("errors.json")} | {200}
    answers = {row["id"]: row for row in written("examples.json")}
    assert {row["status"] for row in answers.values()} <= codes
    assert answers["inspect"]["status"] == answers["validate"]["status"] == 200
    assert json.loads(answers["refused"]["answer"])["error"]["code"] == "empty_file"


@pytest.mark.req("REQ-36")
def test_each_documented_call_names_a_route_and_a_file_that_exist():
    routes = {row["path"] for row in written("openapi.json")}
    for row in written("examples.json"):
        assert row["call"].split(site_interfaces.HOST)[1] in routes
        for file in re.findall(r"@(samples/\S+)", row["call"]):
            assert (ROOT / file).is_file()


@pytest.mark.req("REQ-36")
def test_each_app_command_names_a_file_that_exists_or_asks_for_help():
    for row in written("cli.json"):
        needs_input = any(option["required"] for option in row["options"])
        last = row["call"].split()[-1]
        assert not needs_input or last == "--help" or (ROOT / last).is_file(), row["name"]


@pytest.mark.req("REQ-29")
def test_the_site_data_names_synthetic_files_only():
    listed = (ROOT / "eval/test-files.sha256").read_text(encoding="utf-8")
    for row in written("cases.json"):
        assert row["file"] in listed or row["file"].startswith(("tests/", "samples/"))


@pytest.mark.req("REQ-36")
def test_the_site_data_holds_no_path_of_this_computer():
    for name, text in RENDERED.items():
        assert str(Path.home()) not in text, name


@pytest.mark.req("REQ-36")
def test_a_result_file_with_no_verdict_stops_the_export(tmp_path: Path):
    with pytest.raises(SystemExit, match="overall"):
        site_evals.results(eval_folder(tmp_path, "- Overall: ", "- Verdict: "))


@pytest.mark.req("REQ-36")
def test_a_result_for_an_unknown_case_stops_the_export(tmp_path: Path):
    with pytest.raises(SystemExit, match="same cases"):
        site_evals.cases(eval_folder(tmp_path, "- Case synthetic-formula", "- Case synthetic-gone"))


@pytest.mark.req("REQ-36")
def test_a_route_with_no_words_in_the_guide_stops_the_export(tmp_path: Path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/interfaces.md").write_text("no table\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="has no row for"):
        site_interfaces.openapi(tmp_path)
