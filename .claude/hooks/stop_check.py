"""Keep Claude working once while ruff finds problems in the Python files changed in git.

Stop. Fails open: a hook that cannot run never holds Claude in the turn. A backstop, no tests run.
Spec: stop_check_test.py.
"""

from __future__ import annotations

import sys

if sys.version_info < (3, 11):
    sys.stderr.write(
        f"stop_check: python-too-old: python3 is {sys.version_info[0]}.{sys.version_info[1]}"
        ", 3.11 or newer is needed. Install Python 3.11+ and put it first on PATH.\n"
    )
    sys.exit(1)

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from hook_io import (
    SILENT,
    HookError,
    OnFailure,
    Outcome,
    block,
    path_tool,
    project_root,
    read_event,
    ruff_config,
    run,
    run_tool,
    venv_tool,
)

HOOK = "stop_check"
EVENT = "Stop"
ON_FAILURE: OnFailure = "continue"
GIT_SECONDS = 2
CHECK_SECONDS = 4
WORST_CASE_SECONDS = 2 * GIT_SECONDS + CHECK_SECONDS
MAX_FILES = 200
MAX_LINES = 40
NO_PROGRAMS = ("-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null")
"""A repository config can name programs that git starts by itself. These options turn off two of them."""
TOP = (*NO_PROGRAMS, "rev-parse", "--show-toplevel")
STATUS = (
    *NO_PROGRAMS,
    *("status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignore-submodules=all", "--", "*.py"),
)
CHECK = ("--no-cache", "--force-exclude", "--output-format", "concise", "--")
FAILED = (
    "ruff finds problems in the Python files you changed. Fix them before you finish; if a "
    "problem is not from your change, say so in your answer.\n{lines}"
)


@dataclass(frozen=True)
class CheckResult:
    passed: bool
    output: str


def last_lines(output: str) -> str:
    return "\n".join(output.strip().splitlines()[-MAX_LINES:])


def decide(result: CheckResult) -> Outcome:
    if result.passed:
        return SILENT
    return block(FAILED.format(lines=last_lines(result.output)))


def parse_status(output: str) -> tuple[str, ...]:
    """Paths from `git status --porcelain=v1 -z`: renames carry the old path next, deletes are dropped."""
    entries = output.split("\0")
    names: list[str] = []
    skip = False
    for entry in entries:
        if skip:
            skip = False
            continue
        if len(entry) < 4:
            continue
        code, name = entry[:2], entry[3:]
        skip = "R" in code or "C" in code
        if "D" not in code:
            names.append(name)
    return tuple(names)


def existing_files(top: Path, names: tuple[str, ...]) -> tuple[str, ...]:
    """Regular .py files that stay inside the repository after symlinks are followed."""
    real_top = top.resolve()
    kept = [
        name
        for name in names
        if name.endswith(".py") and (top / name).resolve().is_relative_to(real_top) and (top / name).is_file()
    ]
    return tuple(kept[:MAX_FILES])


def is_repo_top(git: Path, root: Path) -> bool:
    """A repository that starts above the project is not the project's: its config and files stay out."""
    done = run_tool([str(git), *TOP], root, GIT_SECONDS)
    found = done.stdout.strip()
    return done.returncode == 0 and bool(found) and Path(found).resolve() == root.resolve()


def changed_files(git: Path, top: Path) -> tuple[str, ...]:
    done = run_tool([str(git), *STATUS], top, GIT_SECONDS)
    if done.returncode != 0:
        raise HookError("tool-failed", f"git exited {done.returncode}", "Run git status by hand")
    return existing_files(top, parse_status(done.stdout))


def answer(raw: str, env: Mapping[str, str]) -> Outcome:
    event = read_event(raw)
    if event.get("stop_hook_active") is True:
        return SILENT
    root = project_root(event.text("cwd"), env)
    if root is None:
        return SILENT
    git, ruff = path_tool("git", root), venv_tool("ruff", root)
    if not git or not ruff or not is_repo_top(git, root):
        return SILENT
    files = changed_files(git, root)
    if not files:
        return SILENT
    done = run_tool([str(ruff), "check", *ruff_config(root), *CHECK, *files], root, CHECK_SECONDS)
    if done.returncode not in (0, 1):
        raise HookError("tool-failed", f"ruff exited {done.returncode}", "Run ruff check by hand")
    return decide(CheckResult(done.returncode == 0, done.stdout))


def main(argv: list[str]) -> int:
    del argv
    return run(HOOK, EVENT, answer, ON_FAILURE)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
