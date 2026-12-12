"""Format and fix the one Python file Claude just wrote, inside the project only.

PostToolUse on Edit|Write. Fails open: a hook that cannot run never blocks. A backstop.
Spec: post_edit_ruff_test.py.
"""

from __future__ import annotations

import sys

if sys.version_info < (3, 11):
    sys.stderr.write(
        f"post_edit_ruff: python-too-old: python3 is {sys.version_info[0]}.{sys.version_info[1]}"
        ", 3.11 or newer is needed. Install Python 3.11+ and put it first on PATH.\n"
    )
    sys.exit(1)

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from hook_io import (
    SILENT,
    HookError,
    OnFailure,
    Outcome,
    project_root,
    read_event,
    ruff_config,
    run,
    run_tool,
    venv_tool,
)

HOOK = "post_edit_ruff"
EVENT = "PostToolUse"
ON_FAILURE: OnFailure = "continue"
TOOLS = frozenset({"Edit", "Write"})
SUFFIX = ".py"
TOOL_SECONDS = 4
WORST_CASE_SECONDS = 2 * TOOL_SECONDS
FIX_ARGS = ("check", "--fix", "--unfixable", "F401", "--quiet", "--no-cache", "--force-exclude")
"""F401 stays unfixable so an import added before its use is not deleted between two edits."""
FORMAT_ARGS = ("format", "--quiet", "--no-cache", "--force-exclude")
BAD_PATH = "tool_input.file_path is not an absolute path"
UNRESOLVABLE = "tool_input.file_path cannot be resolved"


@dataclass(frozen=True)
class Facts:
    tool: str
    written: Path
    resolved: Path
    roots: tuple[Path, ...]
    resolved_root: Path
    is_file: bool


def inside(path: Path, roots: tuple[Path, ...]) -> bool:
    return any(path.is_relative_to(root) for root in roots)


def decide(facts: Facts) -> tuple[tuple[str, ...], ...]:
    """The ruff arguments to run, in order; empty when the edit is not ours to touch."""
    if facts.tool not in TOOLS or facts.resolved.suffix != SUFFIX or not facts.is_file:
        return ()
    if not inside(facts.written, facts.roots) or not facts.resolved.is_relative_to(facts.resolved_root):
        return ()
    target = str(facts.resolved)
    return ((*FIX_ARGS, target), (*FORMAT_ARGS, target))


def written_path(raw_path: str) -> Path:
    if not raw_path or "\0" in raw_path or not Path(raw_path).is_absolute():
        raise HookError("unreadable-input", BAD_PATH)
    return Path(os.path.normpath(raw_path))


def gather(tool: str, raw_path: str, root: Path) -> Facts:
    written = written_path(raw_path)
    try:
        resolved, resolved_root = written.resolve(), root.resolve()
    except (OSError, RuntimeError, ValueError) as error:
        raise HookError("unreadable-input", UNRESOLVABLE) from error
    roots = (Path(os.path.normpath(root)), resolved_root)
    return Facts(tool, written, resolved, roots, resolved_root, resolved.is_file())


def answer(raw: str, env: Mapping[str, str]) -> Outcome:
    """Report a bad path even when there is nothing to do."""
    event = read_event(raw)
    raw_path = event.text("tool_input", "file_path")
    if event.text("tool_name") not in TOOLS or not raw_path.endswith(SUFFIX):
        return SILENT
    written_path(raw_path)
    root = project_root(event.text("cwd"), env)
    if root is None:
        return SILENT
    commands = decide(gather(event.text("tool_name"), raw_path, root))
    ruff = venv_tool("ruff", root) if commands else None
    if ruff is None:
        return SILENT
    for command, *args in commands:
        run_tool([str(ruff), command, *ruff_config(root), *args], root, TOOL_SECONDS)
    return SILENT


def main(argv: list[str]) -> int:
    del argv
    return run(HOOK, EVENT, answer, ON_FAILURE)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
