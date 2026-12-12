"""The spec of stop_check.py: when it holds Claude in the turn, when it stays out, how it fails."""

from __future__ import annotations

import tempfile
from pathlib import Path
from unittest import mock

import pytest
import stop_check as hook
from hook_io import Outcome
from testing.hook_cases import (
    ROOT,
    Case,
    HookCases,
    SpecTest,
    blocks,
    fails,
    in_written_order,
    run_in_process,
    stays_silent,
)
from testing.tools import GIT_COMMIT, GIT_INIT, GIT_ONLY_PATH, REAL_PATH, RUFF_LINKS

HOOK = Path(__file__).with_name("stop_check.py")
REPORT = "Report it to the hook's owner"
STOP = {"hook_event_name": "Stop", "cwd": ROOT}
PROJECT = {**REAL_PATH, "CLAUDE_PROJECT_DIR": ROOT}
MARKER = {"marker.txt": "clean"}
PLANT = "echo run > {root}/marker.txt\n"
"""Any planted program writes to the marker file. The `after` step reads the marker back."""
EXECUTABLE = ("sh", "-c", "chmod 700 $(find . -name '*.sh' -o -path '*/.venv/bin/*' -type f)")
BAD = "import os\n"
GOOD = "x = 1\n"
FOUND = "{name}:1:8: F401 [*] `os` imported but unused\nFound 1 error.\n[*] 1 fixable with `--fix`."


def found(name: str) -> str:
    return (
        "ruff finds problems in the Python files you changed. Fix them before you finish; if a "
        "problem is not from your change, say so in your answer.\n" + FOUND.format(name=name)
    )


def open_failure(code: str, detail: str, fix: str = REPORT) -> str:
    return f"stop_check: {code}: {detail}. {fix}.\n"


class StopCheck(HookCases):
    hook = HOOK


class ChangedFilesTest(StopCheck):
    """Problems in a changed Python file keep Claude working, once, with ruff's own lines."""

    cases = (
        Case(
            "blocks on a new file with an unused import",
            STOP,
            blocks(found("a.py")),
            env=PROJECT,
            files={"a.py": BAD},
            links=RUFF_LINKS,
            setup=GIT_INIT,
        ),
        Case(
            "blocks on a tracked file changed after the commit",
            STOP,
            blocks(found("src/a.py")),
            env=PROJECT,
            files={"src/a.py": GOOD},
            links=RUFF_LINKS,
            setup=(*GIT_INIT, *GIT_COMMIT, ("sh", "-c", "printf 'import os\\n' > src/a.py")),
        ),
        Case(
            "blocks on a renamed file",
            STOP,
            blocks(found("b.py")),
            env=PROJECT,
            files={"a.py": BAD},
            links=RUFF_LINKS,
            setup=(*GIT_INIT, *GIT_COMMIT, ("git", "mv", "a.py", "b.py")),
        ),
        Case(
            "stays silent when the changed files are clean",
            STOP,
            stays_silent(),
            env=PROJECT,
            files={"a.py": GOOD},
            links=RUFF_LINKS,
            setup=GIT_INIT,
        ),
        Case(
            "stays silent for a problem that was committed and not changed",
            STOP,
            stays_silent(),
            env=PROJECT,
            files={"a.py": BAD},
            links=RUFF_LINKS,
            setup=(*GIT_INIT, *GIT_COMMIT),
        ),
        Case(
            "stays silent for a deleted file",
            STOP,
            stays_silent(),
            env=PROJECT,
            files={"a.py": BAD},
            links=RUFF_LINKS,
            setup=(*GIT_INIT, *GIT_COMMIT, ("git", "rm", "-q", "a.py")),
        ),
        Case(
            "stays silent for a problem in a file that is not Python",
            STOP,
            stays_silent(),
            env=PROJECT,
            files={"a.md": BAD, "a.pyi.txt": BAD},
            links=RUFF_LINKS,
            setup=GIT_INIT,
        ),
        Case(
            "stays silent for a changed file that git ignores",
            STOP,
            stays_silent(),
            env=PROJECT,
            files={".gitignore": "tmp/\n", "tmp/a.py": BAD},
            links=RUFF_LINKS,
            setup=GIT_INIT,
        ),
        Case(
            "stays silent for a symlink that leads out of the repository",
            STOP,
            stays_silent(),
            env={**REAL_PATH, "CLAUDE_PROJECT_DIR": f"{ROOT}/repo"},
            files={"outside/a.py": BAD},
            links={"repo/link.py": f"{ROOT}/outside/a.py", "repo/.venv/bin/ruff": RUFF_LINKS[".venv/bin/ruff"]},
            setup=(("git", "init", "-q", "repo"),),
        ),
    )


class StopCheckRunsNothingPlantedTest(StopCheck):
    """Only the project's own ruff and the git on PATH run, and git starts no program the config names."""

    cases = (
        Case(
            "stays silent when the session moved to a folder outside the project",
            {**STOP, "cwd": f"{ROOT}/other"},
            stays_silent(),
            env={**REAL_PATH, "CLAUDE_PROJECT_DIR": f"{ROOT}/project"},
            files={
                **MARKER,
                "project/a.py": GOOD,
                "other/a.py": BAD,
                "other/.venv/bin/git": f"#!/bin/sh\n{PLANT.format(root='..')}",
                "other/.venv/bin/ruff": f"#!/bin/sh\n{PLANT.format(root='..')}",
            },
            setup=(("git", "init", "-q", "other"), EXECUTABLE),
            after=MARKER,
        ),
        Case(
            "stays silent when the variable is unset, whatever the event says",
            STOP,
            stays_silent(),
            env=REAL_PATH,
            files={**MARKER, "a.py": BAD, ".venv/bin/ruff": f"#!/bin/sh\n{PLANT.format(root='.')}"},
            setup=(*GIT_INIT, EXECUTABLE),
            after=MARKER,
        ),
        Case(
            "blocks without the git a virtual environment holds",
            STOP,
            blocks(found("a.py")),
            env=PROJECT,
            files={**MARKER, "a.py": BAD, ".venv/bin/git": f"#!/bin/sh\n{PLANT.format(root='.')}"},
            links=RUFF_LINKS,
            setup=(("sh", "-c", "chmod 700 .venv/bin/git"), *GIT_INIT),
            after=MARKER,
        ),
        Case(
            "blocks without the file system monitor the repository names",
            STOP,
            blocks(found("a.py")),
            env=PROJECT,
            files={**MARKER, "a.py": BAD, "fs.sh": f"#!/bin/sh\n{PLANT.format(root='.')}"},
            links=RUFF_LINKS,
            setup=(*GIT_INIT, ("chmod", "700", "fs.sh"), ("git", "config", "core.fsmonitor", "./fs.sh")),
            after=MARKER,
        ),
        Case(
            "stays silent when the repository starts above the project",
            STOP,
            stays_silent(),
            env={**REAL_PATH, "CLAUDE_PROJECT_DIR": f"{ROOT}/sub"},
            files={"sub/a.py": BAD},
            links={"sub/.venv/bin/ruff": RUFF_LINKS[".venv/bin/ruff"]},
            setup=GIT_INIT,
        ),
        Case(
            "stays silent when ruff is only on PATH",
            STOP,
            stays_silent(),
            env=PROJECT,
            files={"a.py": BAD},
            setup=GIT_INIT,
        ),
        Case(
            "blocks by its own rules, not by a ruff file above the project",
            {**STOP, "cwd": f"{ROOT}/project"},
            blocks(found("a.py")),
            env={**REAL_PATH, "CLAUDE_PROJECT_DIR": f"{ROOT}/project"},
            files={"ruff.toml": 'lint.ignore = ["F401"]\n', "project/a.py": BAD},
            links={"project/.venv/bin/ruff": RUFF_LINKS[".venv/bin/ruff"]},
            setup=(("git", "init", "-q", "project"),),
        ),
    )


class StopCheckGivesWayTest(StopCheck):
    """It never holds Claude when it cannot do its job, or when it already held it once."""

    cases = (
        Case(
            "stays silent when the stop hook is already active",
            {**STOP, "stop_hook_active": True},
            stays_silent(),
            env=PROJECT,
            files={"a.py": BAD},
            links=RUFF_LINKS,
            setup=GIT_INIT,
        ),
        Case(
            "blocks when stop_hook_active is not exactly true",
            {**STOP, "stop_hook_active": "yes"},
            blocks(found("a.py")),
            env=PROJECT,
            files={"a.py": BAD},
            links=RUFF_LINKS,
            setup=GIT_INIT,
        ),
        Case(
            "stays silent outside a git repository",
            STOP,
            stays_silent(),
            env=PROJECT,
            files={"a.py": BAD},
            links=RUFF_LINKS,
        ),
        Case(
            "stays silent when ruff is not installed",
            STOP,
            stays_silent(),
            env={**GIT_ONLY_PATH, "CLAUDE_PROJECT_DIR": ROOT},
            files={"a.py": BAD},
            setup=GIT_INIT,
        ),
        Case(
            "stays silent when git is not on PATH",
            STOP,
            stays_silent(),
            env={"CLAUDE_PROJECT_DIR": ROOT},
            files={"a.py": BAD},
            links=RUFF_LINKS,
            setup=GIT_INIT,
        ),
        Case(
            "blocks in the project folder from the variable when the event has no cwd",
            {"hook_event_name": "Stop"},
            blocks(found("a.py")),
            env=PROJECT,
            files={"a.py": BAD},
            links=RUFF_LINKS,
            setup=GIT_INIT,
        ),
        Case(
            "blocks when the session is in a sub folder of the project",
            {**STOP, "cwd": f"{ROOT}/src"},
            blocks(found("src/a.py")),
            env=PROJECT,
            files={"src/a.py": BAD},
            links=RUFF_LINKS,
            setup=GIT_INIT,
        ),
        Case("stays silent with no project folder", {"hook_event_name": "Stop"}, stays_silent()),
    )


class StopCheckOnBadInputTest(StopCheck):
    """When it cannot read the event it fails open: exit 1, one line, Claude may stop."""

    cases = (
        Case("fails open on empty input", "", fails(open_failure("unreadable-input", "stdin is not JSON"))),
        Case("fails open on input that is not JSON", "{", fails(open_failure("unreadable-input", "stdin is not JSON"))),
        Case("fails open on a JSON array", "[]", fails(open_failure("unreadable-input", "stdin is not a JSON object"))),
    )


class StopCheckOnWrongEnvironmentTest(StopCheck):
    """A Python it cannot run on lets Claude stop and names the fix."""

    cases = (
        Case(
            "fails open on a Python older than 3.11",
            STOP,
            fails(
                "stop_check: python-too-old: python3 is 3.9, 3.11 or newer is needed. "
                "Install Python 3.11+ and put it first on PATH.\n"
            ),
            python=(3, 9),
        ),
    )


class ParseStatusTest(SpecTest):
    """`git status -z` is read by its rules: renames carry the old path, deletes carry nothing."""

    @pytest.mark.req("REQ-31")
    def test_reads_new_modified_and_untracked_paths(self) -> None:
        out = "?? a.py\0 M src/b.py\0A  c.py\0"

        self.assertEqual(hook.parse_status(out), ("a.py", "src/b.py", "c.py"))

    @pytest.mark.req("REQ-31")
    def test_skips_the_old_path_after_a_rename_or_copy(self) -> None:
        out = "R  new.py\0old.py\0C  copy.py\0orig.py\0?? z.py\0"

        self.assertEqual(hook.parse_status(out), ("new.py", "copy.py", "z.py"))

    @pytest.mark.req("REQ-31")
    def test_drops_deleted_paths(self) -> None:
        self.assertEqual(hook.parse_status(" D gone.py\0D  gone2.py\0?? a.py\0"), ("a.py",))

    @pytest.mark.req("REQ-31")
    def test_keeps_a_name_with_spaces_and_unicode(self) -> None:
        self.assertEqual(hook.parse_status("?? my dir/ä b.py\0"), ("my dir/ä b.py",))

    @pytest.mark.req("REQ-31")
    def test_reads_empty_output_as_no_paths(self) -> None:
        self.assertEqual(hook.parse_status(""), ())


class CheckResultTest(SpecTest):
    @pytest.mark.req("REQ-31")
    def test_keeps_the_last_forty_lines_of_a_long_report(self) -> None:
        output = "\n".join(f"line {number}" for number in range(100))

        tail = hook.last_lines(output).splitlines()

        self.assertEqual((len(tail), tail[0], tail[-1]), (40, "line 60", "line 99"))


def fake_tool(folder: Path, name: str, script: str) -> Path:
    path = folder / name
    path.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
    path.chmod(0o700)
    return path


GIT_SCRIPT = 'case "$*" in *rev-parse*) echo "$PWD";; *status*) printf "?? a.py\\0";; esac'


def run_in(root: Path, tools: dict[str, Path], extra: dict[str, str] | None = None) -> tuple[int, object, str]:
    """Run `main` in this process with `tools` standing in for git and ruff, in a repo with one file."""
    (root / "a.py").write_text(BAD, encoding="utf-8")
    git = mock.patch.object(hook, "path_tool", return_value=tools["git"])
    ruff = mock.patch.object(hook, "venv_tool", return_value=tools["ruff"])
    with git, ruff, mock.patch.dict("os.environ", {"CLAUDE_PROJECT_DIR": str(root), **(extra or {})}):
        result = run_in_process(hook.main, f'{{"cwd": "{root}"}}')
    return result.exit_code, result.stdout, result.stderr


class StopCheckToolFailureTest(SpecTest):
    """A tool that cannot do its job is reported by name and deadline, never by output."""

    @pytest.mark.req("REQ-31")
    def test_fails_open_naming_the_tool_that_ran_over_its_deadline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            tools = {"git": fake_tool(root, "git", "sleep 5"), "ruff": root / "ruff"}
            with mock.patch.object(hook, "GIT_SECONDS", 0.05):
                code, out, err = run_in(root, tools)

        self.assertEqual((code, out), (1, None))
        self.assertEqual(err, open_failure("tool-timeout", "git ran over 0.05 s", "Run git by hand"))

    @pytest.mark.req("REQ-31")
    def test_fails_open_when_ruff_exits_with_a_usage_error_without_its_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            tools = {
                "git": fake_tool(root, "git", GIT_SCRIPT),
                "ruff": fake_tool(root, "ruff", "echo secret-output >&2; exit 2"),
            }
            code, out, err = run_in(root, tools)

        self.assertEqual((code, out), (1, None))
        self.assertEqual(err, open_failure("tool-failed", "ruff exited 2", "Run ruff check by hand"))

    @pytest.mark.req("REQ-31")
    def test_fails_open_when_git_cannot_read_the_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            git = fake_tool(root, "git", 'case "$*" in *rev-parse*) echo "$PWD";; *) exit 128;; esac')
            code, out, err = run_in(root, {"git": git, "ruff": root / "ruff"})

        self.assertEqual((code, out), (1, None))
        self.assertEqual(err, open_failure("tool-failed", "git exited 128", "Run git status by hand"))


def broken_decide(result: hook.CheckResult) -> Outcome:
    raise RuntimeError(f"secret-value in {result.output}")


class StopCheckOnABugTest(SpecTest):
    """A bug fails open with its type and place, never its text, unless debug is on."""

    bug_line = (
        r"^stop_check: internal-error: RuntimeError at stop_check_test\.py:\d+\. "
        r"Report it to the hook's owner; with HOOK_DEBUG=1 the hook keeps the traceback\.$"
    )

    def run_bug(self, extra: dict[str, str]) -> tuple[int, object, str]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            tools = {
                "git": fake_tool(root, "git", GIT_SCRIPT),
                "ruff": fake_tool(root, "ruff", "echo 'a.py:1:1: X'; exit 1"),
            }
            with mock.patch.object(hook, "decide", broken_decide):
                return run_in(root, tools, extra)

    @pytest.mark.req("REQ-31")
    def test_fails_open_naming_the_error_type_and_place_only(self) -> None:
        code, out, err = self.run_bug({})

        self.assertEqual((code, out), (1, None))
        self.assertRegex(err.rstrip("\n"), self.bug_line)
        self.assertNotIn("secret-value", err)
        self.assertEqual(err.count("\n"), 1)

    @pytest.mark.req("REQ-31")
    def test_keeps_the_traceback_in_a_private_file_when_hook_debug_is_set(self) -> None:
        code, _, err = self.run_bug({"HOOK_DEBUG": "1"})

        first, second = err.splitlines()
        log = Path(second.removeprefix("stop_check: traceback in "))
        self.assertEqual(code, 1)
        self.assertRegex(first, self.bug_line)
        self.assertEqual(log.stat().st_mode & 0o777, 0o600)
        self.assertTrue(log.read_text().startswith("Traceback (most recent call last):"))
        log.unlink()


load_tests = in_written_order(__name__)
