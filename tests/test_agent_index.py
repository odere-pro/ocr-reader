"""The README frontmatter and llms.txt are the index other agents read: they must parse and point at real files."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
LLMS = ROOT / "llms.txt"
FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---\n", re.S)
LINK_RE = re.compile(r"^- \[[^\]]+\]\(([^)]+)\)(?:: .+)?$")


def frontmatter() -> dict:
    match = FRONTMATTER_RE.match(README.read_text())
    assert match, "README.md starts with no YAML frontmatter"
    return yaml.safe_load(match[1])


def project() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]


@pytest.mark.req("REQ-28")
def test_readme_frontmatter_names_the_project_its_tags_and_llms_txt():
    meta = frontmatter()
    assert meta["title"] == project()["name"]
    assert meta["description"] == project()["description"]
    assert meta["version"] == project()["version"]
    assert meta["llms_txt"] == LLMS.name
    assert LLMS.is_file()
    tags = meta["tags"]
    assert tags
    assert all(re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", tag) for tag in tags)
    assert len(tags) == len(set(tags))


@pytest.mark.req("REQ-28")
def test_llms_txt_has_the_title_and_summary_of_the_readme():
    lines = LLMS.read_text().splitlines()
    meta = frontmatter()
    assert lines[0] == f"# {meta['title']}"
    assert lines[2] == f"> {meta['description']}"


@pytest.mark.req("REQ-28")
def test_every_llms_txt_link_is_a_file_in_the_repo():
    links = [m[1] for line in LLMS.read_text().splitlines() if (m := LINK_RE.match(line))]
    assert len(links) >= 10
    missing = [link for link in links if not (ROOT / link).is_file()]
    assert not missing, f"llms.txt links to missing files: {missing}"


@pytest.mark.req("REQ-28")
def test_llms_txt_lists_every_guide_and_agents_file():
    text = LLMS.read_text()
    wanted = [p.relative_to(ROOT).as_posix() for p in sorted((ROOT / "docs").glob("*.md"))]
    wanted += [p.relative_to(ROOT).as_posix() for p in sorted((ROOT / "src").rglob("AGENTS.md"))]
    absent = [path for path in wanted if f"]({path})" not in text]
    assert not absent, f"llms.txt does not list: {absent}"
