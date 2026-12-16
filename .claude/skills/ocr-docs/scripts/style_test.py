from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPTS = Path(__file__).resolve().parent


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


style_lint = _load("style_lint")
docs_check = _load("docs_check")


def _lint(tmp_path: Path, name: str, text: str, *extra: str) -> tuple[int, list[str]]:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    findings = style_lint.lint_file(path, set(style_lint.ALL_RULES), {t.lower() for t in extra})
    return (1 if findings else 0), findings


def _words(n: int) -> str:
    return " ".join(f"w{i}" for i in range(n))


@pytest.mark.req("REQ-31")
def test_long_sentence_is_left_to_the_kit_lint(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from devkit_lints import lint_style

    _, findings = _lint(tmp_path, "a.md", f"{_words(30)}.\n")
    code = lint_style.main(["--root", str(tmp_path)])
    assert findings == []
    assert code == 1
    assert "ST-01" in capsys.readouterr().out


@pytest.mark.req("REQ-31")
def test_tables_code_and_headings_are_ignored(tmp_path: Path) -> None:
    text = f"# {_words(40)}\n\n| {_words(40)} |\n\n```\n{_words(40)}.\n{_words(40)}.\n```\n"
    _, findings = _lint(tmp_path, "a.md", text)
    assert findings == []


@pytest.mark.req("REQ-31")
def test_four_line_prose_block_is_flagged(tmp_path: Path) -> None:
    _, findings = _lint(tmp_path, "a.md", "one.\ntwo.\nthree.\nfour.\n")
    assert [f for f in findings if "S2" in f] == [
        f"{tmp_path / 'a.md'}:1: S2 prose block of 4 lines (max 3), use a list"
    ]


@pytest.mark.req("REQ-31")
def test_three_line_prose_block_is_fine(tmp_path: Path) -> None:
    _, findings = _lint(tmp_path, "a.md", "one.\ntwo.\nthree.\n")
    assert findings == []


@pytest.mark.req("REQ-31")
def test_agents_file_of_41_lines_is_flagged(tmp_path: Path) -> None:
    body = "".join(f"- item {i}\n" for i in range(41))
    _, findings = _lint(tmp_path, "AGENTS.md", body)
    assert any("S5" in f and "41 lines" in f for f in findings)
    _, ok = _lint(tmp_path, "sub/AGENTS.md", "".join(f"- item {i}\n" for i in range(40)))
    assert ok == []


@pytest.mark.req("REQ-31")
def test_stale_term_is_flagged_even_in_code(tmp_path: Path) -> None:
    _, findings = _lint(tmp_path, "a.md", "```\ntext_model = 1\n```\n")
    assert any("S8" in f and "text_model" in f for f in findings)


@pytest.mark.req("REQ-31")
def test_planned_is_matched_as_a_word_only(tmp_path: Path) -> None:
    _, findings = _lint(tmp_path, "a.md", "This is planned.\n")
    assert any("planned" in f for f in findings)
    _, ok = _lint(tmp_path, "b.md", "The unplanned outage.\n")
    assert ok == []


@pytest.mark.req("REQ-31")
def test_git_history_reference_is_exempt(tmp_path: Path) -> None:
    _, findings = _lint(tmp_path, "a.md", "Run `git show abc123:docs/experiments/x.md` to read it.\n")
    assert findings == []


@pytest.mark.req("REQ-31")
def test_allow_option_skips_a_term(tmp_path: Path) -> None:
    _, findings = _lint(tmp_path, "a.md", "Uses text_model.\n", "text_model")
    assert findings == []


@pytest.mark.req("REQ-31")
def test_off_directive_in_code_does_not_switch_a_rule_off(tmp_path: Path) -> None:
    _, findings = _lint(tmp_path, "a.md", "Write `<!-- style-lint: off S8 -->` first.\nUses text_model.\n")
    assert any("S8" in f for f in findings)
    fenced = "```\n<!-- style-lint: off S8 -->\n```\nUses text_model.\n"
    _, findings = _lint(tmp_path, "b.md", fenced)
    assert any("S8" in f for f in findings)


@pytest.mark.req("REQ-31")
def test_off_directive_switches_a_rule_off(tmp_path: Path) -> None:
    _, findings = _lint(tmp_path, "a.md", "<!-- style-lint: off S8 -->\nUses text_model.\n")
    assert findings == []
    _, findings = _lint(tmp_path, "b.md", "<!-- style-lint: off S2, S8 -->\ntext_model\none.\ntwo.\nthree.\nfour.\n")
    assert findings == []


@pytest.mark.req("REQ-31")
def test_readme_needs_early_code_block(tmp_path: Path) -> None:
    _, findings = _lint(tmp_path, "README.md", "# x\n\n- a\n")
    assert any("S4" in f for f in findings)
    _, ok = _lint(tmp_path, "sub/README.md", "# x\n\n```bash\nmake test\n```\n")
    assert ok == []


@pytest.mark.req("REQ-31")
def test_frontmatter_lines_do_not_count_for_s4_or_s5(tmp_path: Path) -> None:
    front = "---\n" + "".join(f"k{i}: v\n" for i in range(30)) + "---\n"
    body = "# x\n\n" + "- a\n" * 30 + "```bash\nmake test\n```\n" + "- b\n" * 100
    _, ok = _lint(tmp_path, "sub/README.md", front + body)
    assert ok == []
    _, findings = _lint(tmp_path, "sub/README.md", front + body + "- c\n" * 16)
    assert any("S5" in f and "151 lines" in f for f in findings)


@pytest.mark.req("REQ-31")
def test_the_blank_line_after_the_front_matter_does_not_count_for_s5(tmp_path: Path) -> None:
    front = '---\ndescription: "x."\ntags: [agents]\ntimestamp: 2026-12-14T00:00:00Z\n---\n\n'
    _, ok = _lint(tmp_path, "sub/AGENTS.md", front + "# x\n" + "- a\n" * 39)
    assert ok == []
    _, findings = _lint(tmp_path, "sub/AGENTS.md", front + "# x\n" + "- a\n" * 40)
    assert any("S5" in f and "41 lines" in f for f in findings)


@pytest.mark.req("REQ-31")
def test_the_root_agents_file_has_its_own_line_cap() -> None:
    assert style_lint.line_cap("/AGENTS.md") == 60
    assert style_lint.line_cap("/src/AGENTS.md") == 40


@pytest.mark.req("REQ-31")
def test_main_prints_summary_and_exit_code(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = tmp_path / "good.md"
    good.write_text("- fine\n", encoding="utf-8")
    bad = tmp_path / "bad.md"
    bad.write_text("Uses text_model.\n", encoding="utf-8")
    assert style_lint.main([str(good)]) == 0
    assert style_lint.main([str(good), str(bad)]) == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == "1 findings in 2 files"


def _check(tmp_path: Path, text: str) -> list[str]:
    path = tmp_path / "doc.md"
    path.write_text(text, encoding="utf-8")
    return docs_check.check_file(path)


@pytest.mark.req("REQ-31")
def test_links_fences_and_generic_commands_are_left_to_the_kit_lint(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from devkit_lints import lint_links

    (tmp_path / "Makefile").write_text("test:\n\ttrue\n", encoding="utf-8")
    text = "[x](missing.md)\n\n```bash\nmake nosuchtarget\nuv run python -m no_such_mod_xyz\nmake test\n"
    local = _check(tmp_path, text)
    code = lint_links.main(["--root", str(tmp_path)])
    out = capsys.readouterr().out
    assert local == []
    assert code == 1
    assert [c for c in ("D1", "D2", "nosuchtarget", "no_such_mod_xyz") if c not in out] == []


@pytest.mark.req("REQ-31")
def test_unknown_cli_command_is_flagged(tmp_path: Path) -> None:
    problems = _check(tmp_path, "```bash\nuv run ocr-reader nosuchcmd\n```\n")
    assert len(problems) == 1
    assert "D3" in problems[0]


@pytest.mark.req("REQ-31")
def test_known_cli_commands_pass(tmp_path: Path) -> None:
    lines = ["uv run ocr-reader parse x.pdf", "uv run ocr-reader recipes list  # comment", "$ uv run ocr-reader x.pdf"]
    text = "```bash\n" + "\n".join(lines) + "\n```\n"
    assert _check(tmp_path, text) == []


@pytest.mark.req("REQ-31")
def test_unknown_cli_subcommand_is_flagged(tmp_path: Path) -> None:
    problems = _check(tmp_path, "```bash\nuv run ocr-reader recipes nosuchsub\n```\n")
    assert any("D3" in p for p in problems)


@pytest.mark.req("REQ-31")
def test_inline_repo_paths(tmp_path: Path) -> None:
    assert _check(tmp_path, "See `.claude/skills/ocr-docs/SKILL.md`, `pyproject.toml` and `tests/test_*.py`.\n") == []
    problems = _check(tmp_path, "See `src/nope/missing.py` and `docs/nope.md`.\n")
    assert len(problems) == 2
    assert all("D4" in p for p in problems)


@pytest.mark.req("REQ-31")
def test_git_show_span_must_exist(tmp_path: Path) -> None:
    problems = _check(tmp_path, "`git show 0000000:nope.md`\n")
    assert any("D4" in p for p in problems)


@pytest.mark.req("REQ-31")
def test_main_exit_code(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "doc.md"
    path.write_text("`src/nope/missing.py`\n", encoding="utf-8")
    assert docs_check.main([str(path)]) == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == "1 problems in 1 files"


_ADR = (
    "# ADR 0001: T\n\n## Status\n\nAccepted (2026-11-29)\n\n## Context\n\n- **A:** b.\n\n"
    "## Decision\n\n{body}\n\n## Consequences\n\n- **C:** d.\n"
)


@pytest.mark.req("REQ-31")
def test_clean_adr_passes(tmp_path: Path) -> None:
    text = _ADR.format(body="- **One model:** we will use one model. See [ADR 0002](0002-x.md).")
    _, findings = _lint(tmp_path, "docs/adr/0001-t.md", text)
    assert findings == []


@pytest.mark.req("REQ-31")
@pytest.mark.parametrize(
    ("body", "label"),
    [
        ("- **Wiring:** `src/app/wiring.py` builds it.", "repo path"),
        ("- **Size:** see test_size_limits.py:6 for it.", "line reference"),
        ("- **Proof:** git show it to read the log.", "git reference"),
        ("- **Proof:** commit 1a2b3c4 dropped it.", "commit hash"),
    ],
)
def test_adr_project_specifics_are_flagged(tmp_path: Path, body: str, label: str) -> None:
    _, findings = _lint(tmp_path, "docs/adr/0001-t.md", _ADR.format(body=body))
    assert any(f"ADR {label}" in f for f in findings), findings


@pytest.mark.req("REQ-31")
def test_adr_needs_nygard_headings(tmp_path: Path) -> None:
    text = "# ADR 0001: T\n\n## Goal\n\n- **A:** b.\n\n## Decisions\n\n- **B:** c.\n"
    _, findings = _lint(tmp_path, "docs/adr/0001-t.md", text)
    assert any("ADR headings" in f for f in findings), findings


_ENFORCEMENT = "\n## Enforcement\n\n| Rule | Gate | Fails when |\n|---|---|---|\n| **A** | {gate} | It breaks |\n"


@pytest.mark.req("REQ-31")
def test_an_adr_may_end_with_an_enforcement_table_that_names_repo_paths(tmp_path: Path) -> None:
    gate = "`tests/test_x.py::test_y`, `make check`"
    text = _ADR.format(body="- **B:** we will c.") + _ENFORCEMENT.format(gate=gate)
    _, findings = _lint(tmp_path, "docs/adr/0001-t.md", text)
    assert findings == []


@pytest.mark.req("REQ-31")
@pytest.mark.parametrize(
    ("gate", "label"),
    [("`tests/test_x.py:6`", "line reference"), ("commit 1a2b3c4", "commit hash")],
)
def test_the_enforcement_table_still_refuses_lines_and_commits(tmp_path: Path, gate: str, label: str) -> None:
    text = _ADR.format(body="- **B:** we will c.") + _ENFORCEMENT.format(gate=gate)
    _, findings = _lint(tmp_path, "docs/adr/0001-t.md", text)
    assert any(f"ADR {label}" in f for f in findings), findings


@pytest.mark.req("REQ-31")
def test_the_enforcement_table_comes_last(tmp_path: Path) -> None:
    text = _ADR.format(body="- **B:** we will c.").replace(
        "## Consequences", _ENFORCEMENT.format(gate="`make check`") + "\n## Consequences"
    )
    _, findings = _lint(tmp_path, "docs/adr/0001-t.md", text)
    assert any("ADR headings" in f for f in findings), findings


@pytest.mark.req("REQ-31")
def test_adr_rule_skips_other_files(tmp_path: Path) -> None:
    _, findings = _lint(tmp_path, "docs/adr/README.md", "# D\n\n- **Path:** `docs/adr/x.md`.\n")
    assert not any(" ADR " in f for f in findings)


SKILL_OK = "---\nname: ocr-x\ndescription: 'Do x: y. Use when z.'\nargument-hint: '[FILE]'\n---\n# ocr-x\n"


@pytest.mark.req("REQ-31")
def test_skill_front_matter_passes(tmp_path: Path) -> None:
    _, findings = _lint(tmp_path, "skills/ocr-x/SKILL.md", SKILL_OK)
    assert findings == []


@pytest.mark.req("REQ-31")
@pytest.mark.parametrize("line", ["disable-model-invocation: true", "user-invocable: false"])
def test_skill_that_turns_off_an_invocation_is_flagged(tmp_path: Path, line: str) -> None:
    text = SKILL_OK.replace("---\n# ocr-x", f"{line}\n---\n# ocr-x")
    _, findings = _lint(tmp_path, "skills/ocr-x/SKILL.md", text)
    assert any("auto- and user-invocable" in f for f in findings)


@pytest.mark.req("REQ-31")
def test_skill_needs_hint_trigger_and_folder_name(tmp_path: Path) -> None:
    text = "---\nname: other\ndescription: Does x.\n---\n# x\n"
    _, findings = _lint(tmp_path, "skills/ocr-x/SKILL.md", text)
    assert len(findings) == 3
