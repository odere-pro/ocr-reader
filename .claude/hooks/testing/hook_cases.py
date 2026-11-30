"""Run a hook the way Claude Code does, and write its cases as a spec: one `-v` line per case.

Spec: hook_cases_test.py.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable, Mapping
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar
from unittest import mock

RUN_SECONDS = 10
ROOT = "{root}"
PRETEND_PYTHON = "import runpy, sys; sys.version_info = {version}; runpy.run_path(sys.argv[1], run_name='__main__')"


@dataclass(frozen=True)
class Result:
    exit_code: int
    stdout: Any = None
    stderr: str = ""
    verb: str = field(default="", compare=False)
    files: Mapping[str, str] = field(default_factory=dict, compare=False)


def stays_silent() -> Result:
    return Result(0, verb="stays silent")


def _permission(decision: str, reason: str) -> dict[str, Any]:
    specific = {"hookEventName": "PreToolUse", "permissionDecision": decision}
    if reason:
        specific["permissionDecisionReason"] = reason
    return {"hookSpecificOutput": specific}


def denies(reason: str, stderr: str = "") -> Result:
    return Result(0, _permission("deny", reason), stderr, verb="denies")


def asks(reason: str) -> Result:
    return Result(0, _permission("ask", reason), verb="asks")


def allows(reason: str = "") -> Result:
    return Result(0, _permission("allow", reason), verb="allows")


def blocks(reason: str) -> Result:
    return Result(0, {"decision": "block", "reason": reason}, verb="blocks")


def warns(notice: str) -> Result:
    return Result(0, {"systemMessage": notice}, verb="warns")


def fails(stderr: str, exit_code: int = 1) -> Result:
    return Result(exit_code, None, stderr, verb="fails")


def tool_call(tool: str, **tool_input: Any) -> dict[str, Any]:
    return {
        "session_id": "test",
        "hook_event_name": "PreToolUse",
        "tool_name": tool,
        "tool_input": tool_input,
        "tool_use_id": "toolu_test",
    }


def write_call(file_path: str, content: str = "x") -> dict[str, Any]:
    return tool_call("Write", file_path=file_path, content=content)


def edit_call(file_path: str, new_string: str = "b") -> dict[str, Any]:
    return tool_call("Edit", file_path=file_path, old_string="a", new_string=new_string)


def bash_call(command: str) -> dict[str, Any]:
    return tool_call("Bash", command=command, description="test")


@dataclass(frozen=True)
class Case:
    name: str
    given: Mapping[str, Any] | str
    then: Result
    env: Mapping[str, str] = field(default_factory=dict)
    files: Mapping[str, str] = field(default_factory=dict)
    links: Mapping[str, str] = field(default_factory=dict)
    python: tuple[int, int] | None = None
    setup: tuple[tuple[str, ...], ...] = ()
    after: Mapping[str, str] = field(default_factory=dict)


def _setup(root: Path, commands: tuple[tuple[str, ...], ...]) -> None:
    """Run each command once in the case's folder, before the hook: for a git repo the case needs."""
    git_env = {**os.environ, "HOME": str(root), "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
    for argv in commands:
        subprocess.run(argv, cwd=root, env=git_env, capture_output=True, check=True, timeout=RUN_SECONDS)


def _prepare(root: Path, case: Case) -> str:
    for name, text in case.files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    for name, target in case.links.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).symlink_to(target)
    _setup(root, case.setup)
    given = case.given if isinstance(case.given, str) else json.dumps(case.given)
    return given.replace(ROOT, str(root))


def run_hook(hook: Path, case: Case) -> Result:
    """Run the hook as its own process, in an empty folder, with an empty PATH and no
    variables but the case's, so it can rely on nothing the harness does not give it."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        stdin = _prepare(root, case)
        (root / ".empty-path").mkdir()
        extra = {key: value.replace(ROOT, str(root)) for key, value in case.env.items()}
        env = {"PATH": str(root / ".empty-path"), "HOME": str(root), **extra}
        argv = [sys.executable, str(hook)]
        if case.python is not None:
            argv[1:1] = ["-c", PRETEND_PYTHON.format(version=case.python)]
        done = subprocess.run(
            argv,
            input=stdin.encode("utf-8", errors="surrogateescape"),
            capture_output=True,
            cwd=root,
            env=env,
            timeout=RUN_SECONDS,
            check=False,
        )
        out, err = (text.decode("utf-8").replace(str(root), ROOT) for text in (done.stdout, done.stderr))
        files = {name: (root / name).read_text(encoding="utf-8") for name in case.after}
    return Result(done.returncode, json.loads(out) if out else None, err, files=files)


def run_in_process(main: Callable[[list[str]], int], stdin: str) -> Result:
    """Run `main` in this process: only for a case that must patch the hook to break it."""
    out, err = io.StringIO(), io.StringIO()
    fake_stdin = io.TextIOWrapper(io.BytesIO(stdin.encode("utf-8")), encoding="utf-8")
    with mock.patch.object(sys, "stdin", fake_stdin), redirect_stdout(out), redirect_stderr(err):
        code = main([])
    text = out.getvalue()
    return Result(code, json.loads(text) if text else None, err.getvalue())


class SpecTest(unittest.TestCase):
    """A test whose `-v` line is `<Class>: <behaviour in plain words>`."""

    sentences: ClassVar[dict[str, str]] = {}

    def __str__(self) -> str:
        name = self._testMethodName
        sentence = self.sentences.get(name) or name.removeprefix("test_").replace("_", " ")
        return f"{type(self).__name__}: {sentence}"

    def shortDescription(self) -> None:  # unittest's name
        return None


class HookCases(SpecTest):
    """One test per case in `cases`, run against `hook`, in the order written."""

    hook: ClassVar[Path]
    cases: ClassVar[tuple[Case, ...]] = ()

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        cls.sentences = {}
        for number, case in enumerate(cls.cases, start=1):
            if not case.name.startswith(case.then.verb):
                raise ValueError(f"{cls.__name__}: '{case.name}' must start with {case.then.verb}")
            method = f"test_{number:03d}"
            cls.sentences[method] = case.name
            setattr(cls, method, _test_for(case))


def _test_for(case: Case) -> Callable[[HookCases], None]:
    def test(self: HookCases) -> None:
        result = run_hook(self.hook, case)
        self.assertEqual(result, case.then)
        self.assertEqual(result.files, dict(case.after))

    return test


LoadTests = Callable[[unittest.TestLoader, unittest.TestSuite, Any], unittest.TestSuite]


def in_written_order(module_name: str) -> LoadTests:
    def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: Any) -> unittest.TestSuite:
        del tests, pattern
        suite = unittest.TestSuite()
        for value in vars(sys.modules[module_name]).values():
            is_test = isinstance(value, type) and issubclass(value, unittest.TestCase)
            if is_test and value.__module__ == module_name:
                suite.addTests(loader.loadTestsFromTestCase(value))
        return suite

    return load_tests
