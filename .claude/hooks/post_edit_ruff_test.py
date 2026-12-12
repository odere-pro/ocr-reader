"""The spec of post_edit_ruff.py: which edits it formats, what it leaves alone, how it fails."""

from __future__ import annotations

import tempfile
import time
from pathlib import Path
from typing import ClassVar
from unittest import mock

import post_edit_ruff as hook
import pytest
from testing.hook_cases import (
    ROOT,
    Case,
    HookCases,
    SpecTest,
    bash_call,
    edit_call,
    fails,
    in_written_order,
    run_hook,
    run_in_process,
    stays_silent,
    tool_call,
    write_call,
)
from testing.tools import REAL_PATH, RUFF_LINKS

HOOK = Path(__file__).with_name("post_edit_ruff.py")
REPORT = "Report it to the hook's owner"
PROJECT = {"CLAUDE_PROJECT_DIR": ROOT}
MESSY = "import os, sys\nx=1\nprint(sys.argv, os.name)\n"
TIDY = "import os\nimport sys\n\nx = 1\nprint(sys.argv, os.name)\n"
UNUSED = "import os\nx=1\n"
BUG_LINE = (
    r"^post_edit_ruff: internal-error: RuntimeError at post_edit_ruff_test\.py:\d+\. "
    r"Report it to the hook's owner; with HOOK_DEBUG=1 the hook keeps the traceback\.$"
)


def open_failure(code: str, detail: str, fix: str = REPORT) -> str:
    return f"post_edit_ruff: {code}: {detail}. {fix}.\n"


class PostEditRuff(HookCases):
    hook = HOOK


class ProjectPythonFileTest(PostEditRuff):
    """A Python file inside the project is fixed and formatted, and nothing else changes."""

    cases = (
        Case(
            "stays silent after it formats a Write",
            write_call(f"{ROOT}/a.py"),
            stays_silent(),
            env=PROJECT,
            files={"a.py": MESSY},
            links=RUFF_LINKS,
            after={"a.py": TIDY},
        ),
        Case(
            "stays silent after it formats an Edit in a sub folder",
            edit_call(f"{ROOT}/src/a.py"),
            stays_silent(),
            env=PROJECT,
            files={"src/a.py": MESSY},
            links=RUFF_LINKS,
            after={"src/a.py": TIDY},
        ),
        Case(
            "stays silent and keeps an unused import for the next edit",
            write_call(f"{ROOT}/a.py"),
            stays_silent(),
            env=PROJECT,
            files={"a.py": UNUSED},
            links=RUFF_LINKS,
            after={"a.py": "import os\n\nx = 1\n"},
        ),
        Case(
            "stays silent on a file with a syntax error and leaves it as it is",
            write_call(f"{ROOT}/a.py"),
            stays_silent(),
            env=PROJECT,
            files={"a.py": "def (:\n"},
            links=RUFF_LINKS,
            after={"a.py": "def (:\n"},
        ),
        Case(
            "stays silent and leaves the file alone when the variable is unset, whatever the event says",
            write_call(f"{ROOT}/a.py") | {"cwd": ROOT},
            stays_silent(),
            files={"a.py": MESSY},
            links=RUFF_LINKS,
            after={"a.py": MESSY},
        ),
        Case(
            "stays silent and leaves the file alone when ruff is only on PATH",
            write_call(f"{ROOT}/a.py"),
            stays_silent(),
            env={**REAL_PATH, **PROJECT},
            files={"a.py": MESSY},
            after={"a.py": MESSY},
        ),
        Case(
            "stays silent and leaves the file alone when the session moved out of the project",
            write_call(f"{ROOT}/project/a.py") | {"cwd": f"{ROOT}/other"},
            stays_silent(),
            env={"CLAUDE_PROJECT_DIR": f"{ROOT}/project"},
            files={"project/a.py": MESSY, "other/keep.txt": ""},
            links={"project/.venv/bin/ruff": RUFF_LINKS[".venv/bin/ruff"]},
            after={"project/a.py": MESSY},
        ),
        Case(
            "stays silent after it formats without the ruff file above the project",
            write_call(f"{ROOT}/project/a.py"),
            stays_silent(),
            env={"CLAUDE_PROJECT_DIR": f"{ROOT}/project"},
            files={"ruff.toml": 'lint.select = []\nformat.quote-style = "single"\n', "project/a.py": 'x="a"\n'},
            links={"project/.venv/bin/ruff": RUFF_LINKS[".venv/bin/ruff"]},
            after={"project/a.py": 'x = "a"\n'},
        ),
    )


class NotPythonOrNotAnEditTest(PostEditRuff):
    """Other files, other tools and a missing ruff are a no-op."""

    cases = (
        Case(
            "stays silent for a Markdown file",
            write_call(f"{ROOT}/a.md"),
            stays_silent(),
            env=PROJECT,
            files={"a.md": "x=1\n"},
            links=RUFF_LINKS,
            after={"a.md": "x=1\n"},
        ),
        Case(
            "stays silent for a name that only ends alike",
            write_call(f"{ROOT}/a.py.txt"),
            stays_silent(),
            env=PROJECT,
            files={"a.py.txt": "x=1\n"},
            links=RUFF_LINKS,
            after={"a.py.txt": "x=1\n"},
        ),
        Case("stays silent for a Bash call", bash_call("ruff format a.py"), stays_silent()),
        Case(
            "stays silent for a Read",
            tool_call("Read", file_path=f"{ROOT}/a.py"),
            stays_silent(),
            env=PROJECT,
            files={"a.py": MESSY},
            links=RUFF_LINKS,
            after={"a.py": MESSY},
        ),
        Case("stays silent with no tool name", {"tool_input": {"file_path": "/p/a.py"}}, stays_silent()),
        Case("stays silent with a null tool input", {"tool_name": "Edit", "tool_input": None}, stays_silent()),
        Case(
            "stays silent when ruff is not installed",
            write_call(f"{ROOT}/a.py"),
            stays_silent(),
            env=PROJECT,
            files={"a.py": MESSY},
            after={"a.py": MESSY},
        ),
        Case(
            "stays silent for a Python file that does not exist",
            write_call(f"{ROOT}/gone.py"),
            stays_silent(),
            env=PROJECT,
            links=RUFF_LINKS,
        ),
    )


class OutsideTheProjectTest(PostEditRuff):
    """A file that is not inside the project folder is never touched, by any path to it."""

    outside: ClassVar[dict[str, str]] = {"CLAUDE_PROJECT_DIR": f"{ROOT}/project"}
    cases = (
        Case(
            "stays silent for a file next to the project",
            write_call(f"{ROOT}/other/a.py"),
            stays_silent(),
            env=outside,
            files={"other/a.py": MESSY, "project/keep.txt": ""},
            links={"project/.venv": f"{ROOT}/.venv"},
            after={"other/a.py": MESSY},
        ),
        Case(
            "stays silent for a path that climbs out of the project",
            write_call(f"{ROOT}/project/../other/a.py"),
            stays_silent(),
            env=outside,
            files={"other/a.py": MESSY, "project/keep.txt": ""},
            after={"other/a.py": MESSY},
        ),
        Case(
            "stays silent for a symlink that leads out of the project",
            write_call(f"{ROOT}/project/link.py"),
            stays_silent(),
            env=outside,
            files={"other/a.py": MESSY},
            links={"project/link.py": f"{ROOT}/other/a.py", **RUFF_LINKS},
            after={"other/a.py": MESSY},
        ),
    )


class PostEditRuffOnBadInputTest(PostEditRuff):
    """When it cannot read the event it fails open: exit 1, one line, the edit stands."""

    cases = (
        Case("fails open on empty input", "", fails(open_failure("unreadable-input", "stdin is not JSON"))),
        Case("fails open on input that is not JSON", "{", fails(open_failure("unreadable-input", "stdin is not JSON"))),
        Case("fails open on a JSON array", "[]", fails(open_failure("unreadable-input", "stdin is not a JSON object"))),
        Case(
            "fails open on a relative path",
            write_call("src/a.py"),
            fails(open_failure("unreadable-input", "tool_input.file_path is not an absolute path")),
            env=PROJECT,
        ),
        Case(
            "fails open on a path with a NUL byte, without echoing it",
            write_call("/p/token-abc123\x00.py"),
            fails(open_failure("unreadable-input", "tool_input.file_path is not an absolute path")),
            env=PROJECT,
        ),
    )


class PostEditRuffOnWrongEnvironmentTest(PostEditRuff):
    """A Python it cannot run on lets the edit stand and names the fix."""

    cases = (
        Case(
            "fails open on a Python older than 3.11",
            write_call("/p/a.py"),
            fails(
                "post_edit_ruff: python-too-old: python3 is 3.9, 3.11 or newer is needed. "
                "Install Python 3.11+ and put it first on PATH.\n"
            ),
            python=(3, 9),
        ),
    )


def project_with(files: dict[str, str]) -> tuple[tempfile.TemporaryDirectory[str], Path]:
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name).resolve()
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    return tmp, root


class PostEditRuffToolFailureTest(SpecTest):
    """A tool that cannot do its job is reported by name and deadline, never by output."""

    @pytest.mark.req("REQ-31")
    def test_fails_open_naming_the_tool_that_ran_over_its_deadline(self) -> None:
        tmp, root = project_with({"a.py": MESSY})
        stdin = f'{{"tool_name": "Write", "tool_input": {{"file_path": "{root}/a.py"}}}}'
        env = {"CLAUDE_PROJECT_DIR": str(root)}
        script = root / "slow-ruff"
        script.write_text("#!/bin/sh\nsleep 5\n", encoding="utf-8")
        script.chmod(0o700)
        slow = mock.patch.object(hook, "venv_tool", return_value=script)
        with tmp, mock.patch.dict("os.environ", env), slow, mock.patch.object(hook, "TOOL_SECONDS", 0.05):
            result = run_in_process(hook.main, stdin)

        self.assertEqual(
            (result.exit_code, result.stdout, result.stderr),
            (1, None, open_failure("tool-timeout", "slow-ruff ran over 0.05 s", "Run slow-ruff by hand")),
        )

    @pytest.mark.req("REQ-31")
    def test_fails_open_naming_the_tool_that_cannot_start(self) -> None:
        tmp, root = project_with({"a.py": MESSY})
        stdin = f'{{"tool_name": "Write", "tool_input": {{"file_path": "{root}/a.py"}}}}'
        env = {"CLAUDE_PROJECT_DIR": str(root)}
        gone = mock.patch.object(hook, "venv_tool", return_value=root / "no-such-ruff")
        with tmp, mock.patch.dict("os.environ", env), gone:
            result = run_in_process(hook.main, stdin)

        self.assertEqual(
            (result.exit_code, result.stdout, result.stderr),
            (1, None, open_failure("tool-missing", "no-such-ruff cannot be started", "Install no-such-ruff")),
        )


def broken_decide(facts: hook.Facts) -> tuple[tuple[str, ...], ...]:
    raise RuntimeError(f"secret-value in {facts.written}")


class PostEditRuffOnABugTest(SpecTest):
    """A bug fails open with its type and place, never its text, unless debug is on."""

    def run_bug(self, extra: dict[str, str]) -> tuple[int, object, str]:
        tmp, root = project_with({"a.py": MESSY})
        stdin = f'{{"tool_name": "Write", "tool_input": {{"file_path": "{root}/a.py"}}}}'
        env = {"CLAUDE_PROJECT_DIR": str(root), **extra}
        with tmp, mock.patch.dict("os.environ", env), mock.patch.object(hook, "decide", broken_decide):
            result = run_in_process(hook.main, stdin)
        return result.exit_code, result.stdout, result.stderr

    @pytest.mark.req("REQ-31")
    def test_fails_open_naming_the_error_type_and_place_only(self) -> None:
        code, out, err = self.run_bug({})

        self.assertEqual((code, out), (1, None))
        self.assertRegex(err.rstrip("\n"), BUG_LINE)
        self.assertNotIn("secret-value", err)
        self.assertEqual(err.count("\n"), 1)

    @pytest.mark.req("REQ-31")
    def test_keeps_the_traceback_in_a_private_file_when_hook_debug_is_set(self) -> None:
        code, _, err = self.run_bug({"HOOK_DEBUG": "1"})

        first, second = err.splitlines()
        log = Path(second.removeprefix("post_edit_ruff: traceback in "))
        self.assertEqual(code, 1)
        self.assertRegex(first, BUG_LINE)
        self.assertEqual(log.stat().st_mode & 0o777, 0o600)
        self.assertTrue(log.read_text().startswith("Traceback (most recent call last):"))
        log.unlink()


class PostEditRuffSpeedTest(SpecTest):
    @pytest.mark.req("REQ-31")
    @pytest.mark.timing
    def test_answers_a_five_megabyte_write_within_a_second(self) -> None:
        case = Case("stays silent", write_call("/p/big.txt", "x" * 5_000_000), stays_silent())

        started = time.monotonic()
        result = run_hook(HOOK, case)

        self.assertEqual(result, case.then)
        self.assertLess(time.monotonic() - started, 1.0)


load_tests = in_written_order(__name__)
