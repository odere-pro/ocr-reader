"""The edge every hook here shares: read the event, render one answer, report one failure.

Spec: hook_io_test.py and each hook's own test.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

Verdict = Literal["allow", "ask", "deny", "block"]
OnFailure = Literal["block", "continue"]
PERMISSION_VERDICTS = ("allow", "ask", "deny")
EXIT_CODE: dict[OnFailure, int] = {"block": 2, "continue": 1}
DEBUG_ENV = "HOOK_DEBUG"
RUFF_FILES = ("pyproject.toml", "ruff.toml", ".ruff.toml")
MAX_TEXT = 9_000
MAX_MESSAGE = 500
CUT = "\n... (cut)"
REPORT = "Report it to the hook's owner"
INTERNAL_FIX = f"{REPORT}; with {DEBUG_ENV}=1 the hook keeps the traceback"


class HookError(Exception):
    """An expected failure: a stable code, a safe one-line detail, and the fix."""

    def __init__(self, code: str, detail: str, fix: str = REPORT) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail
        self.fix = fix


@dataclass(frozen=True)
class Outcome:
    verdict: Verdict | None = None
    reason: str = ""
    context: str = ""
    notice: str = ""


SILENT = Outcome()


def allow(reason: str = "") -> Outcome:
    return Outcome("allow", reason)


def ask(reason: str) -> Outcome:
    return Outcome("ask", reason)


def deny(reason: str) -> Outcome:
    return Outcome("deny", reason)


def block(reason: str) -> Outcome:
    return Outcome("block", reason)


def inform(context: str) -> Outcome:
    return Outcome(context=context)


def warn(notice: str) -> Outcome:
    return Outcome(notice=notice)


@dataclass(frozen=True)
class Event:
    data: Mapping[str, Any]

    def get(self, *keys: str) -> Any:
        value: Any = self.data
        for key in keys:
            value = value.get(key) if isinstance(value, Mapping) else None
        return value

    def text(self, *keys: str) -> str:
        value = self.get(*keys)
        return value if isinstance(value, str) else ""


def read_event(raw: str) -> Event:
    try:
        data = json.loads(raw)
    except ValueError as error:
        raise HookError("unreadable-input", "stdin is not JSON") from error
    if not isinstance(data, dict):
        raise HookError("unreadable-input", "stdin is not a JSON object")
    return Event(data)


def project_root(cwd: str, env: Mapping[str, str]) -> Path | None:
    """CLAUDE_PROJECT_DIR, or None when it is unset or the event's cwd is outside it.

    Never the cwd itself: a folder the session only moved to may hold planted tools and git config.
    """
    root = Path(env.get("CLAUDE_PROJECT_DIR", ""))
    try:
        inside = Path(cwd or root).resolve().is_relative_to(root.resolve())
        return root if inside and root.is_absolute() and root.is_dir() else None
    except (OSError, RuntimeError, ValueError):
        return None


def venv_tool(name: str, root: Path) -> Path | None:
    """A tool of the project's own virtual environment. None when absent."""
    local = root / ".venv" / "bin" / name
    return local if local.is_file() and os.access(local, os.X_OK) else None


def path_tool(name: str, root: Path) -> Path | None:
    """A tool from PATH. None when absent, or found through a relative entry or inside the project."""
    found = Path(shutil.which(name) or "")
    return found if found.is_absolute() and not found.is_relative_to(root) else None


def ruff_config(root: Path) -> tuple[str, ...]:
    """Ruff walks up from each file to find its settings: stop it from reading any above the project."""
    return () if any((root / name).is_file() for name in RUFF_FILES) else ("--isolated",)


def run_tool(argv: Sequence[str], cwd: Path, seconds: int) -> subprocess.CompletedProcess[str]:
    name = Path(argv[0]).name
    try:
        return subprocess.run(  # noqa: S603 - argument list, fixed tool, no shell
            argv,
            cwd=cwd,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=seconds,
            check=False,
        )
    except (FileNotFoundError, PermissionError) as error:
        raise HookError("tool-missing", f"{name} cannot be started", f"Install {name}") from error
    except subprocess.TimeoutExpired as error:
        raise HookError("tool-timeout", f"{name} ran over {seconds} s", f"Run {name} by hand") from error


def clip(text: str, limit: int = MAX_TEXT) -> str:
    return text if len(text) <= limit else text[: limit - len(CUT)] + CUT


def render(outcome: Outcome, event_name: str) -> str:
    """The stdout for one outcome: one JSON object, or nothing when the hook stays silent."""
    body: dict[str, Any] = {}
    specific: dict[str, Any] = {}
    if outcome.verdict in PERMISSION_VERDICTS:
        if event_name != "PreToolUse":
            raise ValueError(f"{outcome.verdict} is a PreToolUse answer, not {event_name}")
        specific["permissionDecision"] = outcome.verdict
        if outcome.reason:
            specific["permissionDecisionReason"] = clip(outcome.reason)
    elif outcome.verdict == "block":
        body.update(decision="block", reason=clip(outcome.reason))
    if outcome.context:
        specific["additionalContext"] = clip(outcome.context)
    if outcome.notice:
        body["systemMessage"] = clip(outcome.notice)
    if specific:
        body["hookSpecificOutput"] = {"hookEventName": event_name, **specific}
    return json.dumps(body) + "\n" if body else ""


def diagnose(error: Exception) -> HookError:
    """A HookError as it is; any other exception is a bug, named by type and place only."""
    if isinstance(error, HookError):
        return error
    import traceback

    frame = traceback.extract_tb(error.__traceback__)[-1]
    where = f"{Path(frame.filename).name}:{frame.lineno}"
    return HookError("internal-error", f"{type(error).__name__} at {where}", INTERNAL_FIX)


def keep_traceback(hook: str, caught: Exception) -> str:
    """Write the traceback to a new file only this user can read; say where, or why not."""
    import tempfile
    import traceback

    try:
        handle, path = tempfile.mkstemp(prefix=f"{hook}-", suffix=".log")
        with os.fdopen(handle, "w", encoding="utf-8") as log:
            log.write("".join(traceback.format_exception(caught)))
    except OSError as error:
        return f"traceback not written: {type(error).__name__}"
    return f"traceback in {path}"


def failure_line(hook: str, error: HookError) -> str:
    line = f"{hook}: {error.code}: {error.detail}. {error.fix}."
    return " ".join(clip(line, MAX_MESSAGE).split())


Answer = Callable[[str, Mapping[str, str]], Outcome]


def run(hook: str, event_name: str, answer: Answer, on_failure: OnFailure) -> int:
    """Exit 0 with the answer; on any failure, one line on stderr and exit 2 to block or 1
    to let the action go ahead, as `on_failure` and the registration's `onFailure` say."""
    try:
        raw = sys.stdin.buffer.read().decode("utf-8", errors="surrogateescape")
        out = render(answer(raw, os.environ), event_name)
    except Exception as caught:  # every failure gets the same report
        sys.stderr.write(failure_line(hook, diagnose(caught)) + "\n")
        if os.environ.get(DEBUG_ENV) == "1":
            sys.stderr.write(f"{hook}: {keep_traceback(hook, caught)}\n")
        return EXIT_CODE[on_failure]
    sys.stdout.write(out)
    return 0
