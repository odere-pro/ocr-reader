# pii-scan: synthetic
"""commit_lint.py: the ocr-reader subject case, body, plan id and identity rules. The kit lints hold the rest."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent / "commit_lint.py"
spec = importlib.util.spec_from_file_location("commit_lint", SCRIPT)
assert spec is not None
assert spec.loader is not None
lint = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = lint
"""Dataclasses look the module up."""
spec.loader.exec_module(lint)

GOOD = "feat(readers): read MT940 bank files\n\n- one reader module with tests\n- route by content\n"


def codes(text: str) -> list[str]:
    return [p.code for p in lint.lint_message(text)]


@pytest.mark.req("REQ-31")
def test_good_message_passes():
    assert codes(GOOD) == []


@pytest.mark.req("REQ-31")
def test_header_only_passes():
    assert codes("chore(deps): drop unused dependencies\n") == []


@pytest.mark.req("REQ-31")
@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("feat(readers): Add a reader\n", "subject_case"),
        ("feat(readers): add a reader\n\nplain prose\n", "body_not_items"),
        ("feat(readers): add a reader\n\n- " + "word " * 41 + "\n", "body_too_long"),
        ("fix(api): close row R4-8\n", "plan_id"),
        ("fix(api): close TODO-2 items\n", "plan_id"),
    ],
)
def test_rule(text, code):
    assert code in codes(text)


@pytest.mark.req("REQ-31")
def test_rules_the_kit_lints_hold_are_left_to_them():
    assert codes("Add a reader\n\n- item\n\nCo-Authored-By: A <a@b.org>\n") == []


@pytest.mark.req("REQ-31")
@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("Add a reader\n", "bad-header"),
        ("feature(readers): add a reader\n", "bad-type"),
        ("feat(readers): " + "word " * 21 + "\n", "subject-words"),
        ("feat(readers): add a reader\nbody\n", "no-blank-line"),
        ("feat(readers): add a reader\n\n- item\n\nCo-Authored-By: A <a@b.org>\n", "trailer"),
        ("fix(api): drop the path /Users/someone/x\n", "pii"),
    ],
)
def test_kit_commit_lint_holds_the_shape_rules(text, code):
    """The kit lint reads `[commit]` in devkit.toml: a scope, 20 subject words, no trailer at all."""
    from devkit_lints import commit_lint

    settings = commit_lint.Settings.for_root(SCRIPT.parents[4])
    assert code in [p.code for p in commit_lint.lint_message(text, settings)]


OWNER = ("Owner", "owner@example.com")


def _repo(tmp_path: Path, name: str, email: str, message: str) -> Path:
    env_args = ["-c", f"user.name={name}", "-c", f"user.email={email}", "-c", "commit.gpgsign=false"]
    git = ["git", "-C", str(tmp_path)]
    for args in (["init", "-q"], ["config", "user.name", OWNER[0]], ["config", "user.email", OWNER[1]]):
        subprocess.run([*git, *args], check=True)  # noqa: S603  # fixed argv in a temp repo
    (tmp_path / "a.txt").write_text("a\n")
    subprocess.run([*git, "add", "a.txt"], check=True)  # noqa: S603  # fixed argv in a temp repo
    subprocess.run([*git, *env_args, "commit", "-q", "-m", message], check=True)  # noqa: S603
    return tmp_path


@pytest.mark.req("REQ-31")
def test_range_passes_for_configured_identity(tmp_path, capsys):
    repo = _repo(tmp_path, *OWNER, GOOD)
    assert lint.main(["--range", "HEAD", "--root", str(repo)]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True


@pytest.mark.req("REQ-31")
def test_range_flags_other_identity(tmp_path, capsys):
    repo = _repo(tmp_path, "Someone", "someone@corp.test", GOOD)
    assert lint.main(["--range", "HEAD", "--root", str(repo)]) == 1
    problems = json.loads(capsys.readouterr().out)["problems"]
    assert {p["code"] for p in problems} == {"identity"}


@pytest.mark.req("REQ-31")
def test_range_flags_old_placeholder(tmp_path, capsys):
    repo = _repo(tmp_path, "ocr-reader", "noreply@example.com", GOOD)
    assert lint.main(["--range", "HEAD", "--root", str(repo)]) == 1
    problems = json.loads(capsys.readouterr().out)["problems"]
    assert {p["code"] for p in problems} == {"identity"}


@pytest.mark.req("REQ-31")
def test_range_needs_a_configured_identity(tmp_path, capsys, monkeypatch):
    repo = _repo(tmp_path, *OWNER, GOOD)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    subprocess.run(["git", "-C", str(repo), "config", "--unset", "user.email"], check=True)  # noqa: S603, S607
    assert lint.main(["--range", "HEAD", "--root", str(repo)]) == 2
    assert "user.email" in json.loads(capsys.readouterr().out)["error"]


@pytest.mark.req("REQ-31")
def test_file_mode(tmp_path, capsys):
    msg = tmp_path / "msg.txt"
    msg.write_text("Bad header\n")
    msg.write_text("fix(api): close row R4-8\n")
    assert lint.main(["--file", str(msg)]) == 1
    assert json.loads(capsys.readouterr().out)["problems"][0]["code"] == "plan_id"
