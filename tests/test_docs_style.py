import re
import tomllib
from pathlib import Path

import pytest
from devkit_lints import lint_style, ste_check, ste_rules, ste_suggest

ROOT = Path(__file__).resolve().parent.parent
GLOSSARY = ROOT / "docs" / "glossary.md"
LINTS = tomllib.loads((ROOT / "devkit.toml").read_text(encoding="utf-8"))["lints"]
STE_LEVEL = LINTS["ste_level"]
MIN_STE_LEVEL = 1
MAX_STE_FINDINGS = 0
EXTRA_FILES = ("ocr-reader.toml.example",)
TEMPLATES = ROOT / ".claude" / "skills" / "ocr-docs" / "templates"


def _glossary_section(heading: str) -> list[str]:
    section = GLOSSARY.read_text(encoding="utf-8").split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0]
    return re.findall(r"^\| ([^|]+?) \|", section, re.M)[1:]


def _ste_files() -> list[Path]:
    files = [*lint_style.md_files(ROOT), *sorted(TEMPLATES.glob("*.md"))]
    return [*files, *(ROOT / name for name in EXTRA_FILES)]


def _ste_findings(path: Path) -> list[str]:
    suggestion = ste_suggest.suggest(path)
    glossary, keep = ste_rules.project_terms(ROOT)
    vocab = ste_rules.without_kept(ste_rules.load_vocabulary(suggestion.vocab), keep)
    terms = frozenset(_glossary_section("Terms")) | set(glossary)
    found = ste_check.scan(path.read_text(encoding="utf-8"), suggestion.profile, vocab, terms)
    return [f.format(str(path.relative_to(ROOT))) for f in found]


@pytest.mark.req("REQ-35")
def test_the_docs_gate_runs_at_ste_level_one_or_higher() -> None:
    assert STE_LEVEL >= MIN_STE_LEVEL


@pytest.mark.req("REQ-35")
def test_every_markdown_file_passes_lint_style(capsys: pytest.CaptureFixture[str]) -> None:
    code = lint_style.main(["--root", str(ROOT)])
    out = capsys.readouterr().out
    assert code == 0, out


@pytest.mark.req("REQ-35")
def test_every_markdown_file_passes_ste() -> None:
    findings = [line for path in _ste_files() for line in _ste_findings(path)]
    assert len(findings) <= MAX_STE_FINDINGS, "\n".join(findings)


@pytest.mark.req("REQ-35")
def test_ste_glossary_equals_the_glossary_terms() -> None:
    assert sorted(LINTS["ste_glossary"]) == sorted(_glossary_section("Terms"))


@pytest.mark.req("REQ-35")
def test_ste_keep_equals_the_project_words() -> None:
    assert sorted(LINTS["ste_keep"]) == sorted(_glossary_section("Project words"))


@pytest.mark.req("REQ-35")
def test_a_misused_word_fails_the_ste_check(tmp_path: Path) -> None:
    doc = tmp_path / "guide.md"
    doc.write_text("# Guide\n\nYou could fix the bug.\n", encoding="utf-8")
    kinds = {f.kind for f in ste_check.scan(doc.read_text(encoding="utf-8"), "design-proposal", {"bug": "defect"}, ())}
    assert kinds == {"modal-verb", "do-not-use"}
