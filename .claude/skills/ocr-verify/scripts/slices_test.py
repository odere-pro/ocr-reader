from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from slices import main

IDENT = ("-c", "user.name=tester", "-c", "user.email=", "-c", "commit.gpgsign=false")


def git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(root), *IDENT, *args], capture_output=True, text=True, check=True)  # noqa: S603, S607
    return done.stdout.strip()


def write(root: Path, name: str, lines: int) -> None:
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text("".join(f"x{i} = {i}\n" for i in range(lines)), encoding="utf-8")


def commit(root: Path, subject: str) -> None:
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", subject)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q", "-b", "main")
    write(tmp_path, "src/a/big.py", 400)
    commit(tmp_path, "base")
    git(tmp_path, "checkout", "-q", "-b", "work")
    return tmp_path


@pytest.mark.req("REQ-28")
def test_small_commits_pass(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(repo, "src/a/small.py", 20)
    commit(repo, "small")
    assert main(["--base", "main", "--root", str(repo)]) == 0
    out = capsys.readouterr().out
    assert "20/300 small" in out
    assert out.splitlines()[-1] == "slice-check: ok (1 commits)"


@pytest.mark.req("REQ-28")
def test_tests_docs_and_pure_moves_do_not_count(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (repo / "src/b").mkdir()
    git(repo, "mv", "src/a/big.py", "src/b/big.py")
    write(repo, "src/b/tests/test_big.py", 500)
    write(repo, "src/b/test_more.py", 500)
    write(repo, "docs/big.md", 500)
    commit(repo, "move")
    assert main(["--base", "main", "--root", str(repo)]) == 0
    assert "0/300 move" in capsys.readouterr().out


@pytest.mark.req("REQ-28")
def test_one_big_commit_fails_unless_report_only(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(repo, "src/a/new.py", 301)
    commit(repo, "big")
    write(repo, "src/a/other.py", 5)
    commit(repo, "small")
    assert main(["--base", "main", "--root", str(repo)]) == 1
    out = capsys.readouterr().out
    assert "301/300 big" in out
    assert out.splitlines()[-1] == "slice-check: FAIL: 1 of 2 commits over 300 production lines"
    assert main(["--base", "main", "--root", str(repo), "--report"]) == 0


@pytest.mark.req("REQ-28")
def test_a_bad_base_exits_two(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--base", "nope", "--root", str(repo)]) == 2
    assert "slice-check:" in capsys.readouterr().err
