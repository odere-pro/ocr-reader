"""The spec of hook_io.py, and the checks that hold for every hook in this folder."""

from __future__ import annotations

import ast
import importlib
import json
import stat
import tempfile
from pathlib import Path
from typing import Any
from unittest import mock

import hook_io
import pytest
from hook_io import HookError, Outcome
from testing.hook_cases import SpecTest, in_written_order, run_in_process

HERE = Path(__file__).resolve().parent
SETTINGS = HERE.parent / "settings.json"
NOT_HOOKS = {"hook_io", "testing"}
NO_ON_FAILURE = {"Stop", "SubagentStop", "TeammateIdle", "TaskCompleted"}
TIMEOUT_DEFAULT = 600
PLACEHOLDER = "${CLAUDE_PROJECT_DIR}/.claude/hooks/"


def hook_names() -> list[str]:
    return sorted(p.stem for p in HERE.glob("*.py") if p.stem not in NOT_HOOKS and not p.stem.endswith("_test"))


def registrations() -> list[dict[str, Any]]:
    """Every registered handler: its event, matcher and fields."""
    found: list[dict[str, Any]] = []
    hooks = json.loads(SETTINGS.read_text(encoding="utf-8")).get("hooks", {})
    for event, groups in hooks.items():
        for group in groups:
            found.extend({"event": event, "matcher": group.get("matcher"), **h} for h in group["hooks"])
    return found


def registration_of(name: str) -> dict[str, Any]:
    return next(r for r in registrations() if r["args"] == [f"{PLACEHOLDER}{name}.py"])


class EveryHookTest(SpecTest):
    """What the blueprint asks of every hook script, checked on the files themselves."""

    def each(self) -> list[tuple[str, ast.Module, Any]]:
        return [
            (name, ast.parse((HERE / f"{name}.py").read_text(), feature_version=(3, 9)), importlib.import_module(name))
            for name in hook_names()
        ]

    @pytest.mark.req("REQ-31")
    def test_the_folder_holds_hooks(self) -> None:
        self.assertEqual(hook_names(), ["post_edit_ruff", "stop_check"])

    @pytest.mark.req("REQ-31")
    def test_every_hook_parses_under_python_3_9(self) -> None:
        self.assertEqual(len(self.each()), len(hook_names()))

    @pytest.mark.req("REQ-31")
    def test_the_docstring_has_four_lines_at_most_and_names_policy_event_and_spec(self) -> None:
        for name, tree, module in self.each():
            doc = ast.get_docstring(tree) or ""
            lines = [line for line in doc.splitlines() if line.strip()]
            policy = "Fails open" if module.ON_FAILURE == "continue" else "Fails closed"
            with self.subTest(hook=name):
                self.assertLessEqual(len(lines), 4)
                self.assertIn(policy, doc)
                self.assertIn(module.EVENT, doc)
                self.assertIn(f"Spec: {name}_test.py", doc)

    @pytest.mark.req("REQ-31")
    def test_the_version_guard_comes_right_after_the_imports_and_exits_as_the_policy_says(self) -> None:
        for name, tree, module in self.each():
            guard = tree.body[3]
            code = 2 if module.ON_FAILURE == "block" else 1
            with self.subTest(hook=name):
                self.assertIsInstance(tree.body[1], ast.ImportFrom)
                self.assertIsInstance(tree.body[2], ast.Import)
                self.assertIsInstance(guard, ast.If)
                self.assertIn(f"sys.exit({code})", ast.unparse(guard))

    @pytest.mark.req("REQ-31")
    def test_every_hook_has_its_spec_beside_it(self) -> None:
        for name in hook_names():
            with self.subTest(hook=name):
                self.assertTrue((HERE / f"{name}_test.py").is_file())

    @pytest.mark.req("REQ-31")
    def test_every_hook_is_registered_once_in_exec_form_with_python3(self) -> None:
        regs = registrations()
        for name, _, _ in self.each():
            mine = [r for r in regs if name in " ".join(r["args"])]
            with self.subTest(hook=name):
                self.assertEqual(len(mine), 1)
                self.assertEqual((mine[0]["type"], mine[0]["command"]), ("command", "python3"))
                self.assertEqual(mine[0]["args"], [f"{PLACEHOLDER}{name}.py"])

    @pytest.mark.req("REQ-31")
    def test_every_registration_names_its_events_policy_and_a_timeout_above_the_deadlines(self) -> None:
        for name, _, module in self.each():
            reg = registration_of(name)
            with self.subTest(hook=name):
                self.assertEqual(reg["event"], module.EVENT)
                if reg["event"] not in NO_ON_FAILURE:
                    self.assertEqual(reg["onFailure"], module.ON_FAILURE)
                self.assertLess(reg["timeout"], TIMEOUT_DEFAULT)
                self.assertGreater(reg["timeout"], module.WORST_CASE_SECONDS)

    @pytest.mark.req("REQ-31")
    def test_every_hook_that_edits_files_has_a_narrow_exact_matcher(self) -> None:
        self.assertEqual(registration_of("post_edit_ruff")["matcher"], "Edit|Write")
        self.assertIsNone(registration_of("stop_check")["matcher"])

    @pytest.mark.req("REQ-31")
    def test_every_script_in_settings_exists(self) -> None:
        for reg in registrations():
            with self.subTest(script=reg["args"][0]):
                self.assertTrue((HERE / Path(reg["args"][0]).name).is_file())

    @pytest.mark.req("REQ-31")
    def test_no_hook_uses_a_shell_or_dynamic_code(self) -> None:
        banned = ("shell=True", "eval(", "exec(", "pickle", "marshal", "os.system")
        for name in [*hook_names(), "hook_io"]:
            source = (HERE / f"{name}.py").read_text()
            for word in banned:
                with self.subTest(hook=name, word=word):
                    self.assertNotIn(word, source)


class EventTest(SpecTest):
    """Every field is optional, maybe null, maybe of another type."""

    @pytest.mark.req("REQ-31")
    def test_reads_a_nested_text_field(self) -> None:
        event = hook_io.read_event('{"tool_input": {"file_path": "/a.py"}}')

        self.assertEqual(event.text("tool_input", "file_path"), "/a.py")

    @pytest.mark.req("REQ-31")
    def test_reads_missing_null_and_wrong_typed_fields_as_empty(self) -> None:
        event = hook_io.read_event('{"a": null, "b": 3, "c": {"d": []}}')

        self.assertEqual([event.text("a"), event.text("b"), event.text("c", "d"), event.text("z", "y")], [""] * 4)

    @pytest.mark.req("REQ-31")
    def test_refuses_input_that_is_not_a_json_object(self) -> None:
        for raw, detail in (("", "stdin is not JSON"), ("[]", "stdin is not a JSON object")):
            with self.subTest(raw=raw), pytest.raises(HookError) as caught:
                hook_io.read_event(raw)
            self.assertEqual(caught.value.detail, detail)


class RenderTest(SpecTest):
    """One JSON object for an answer, nothing for silence, and the shapes the platform reads."""

    @pytest.mark.req("REQ-31")
    def test_is_empty_for_silence(self) -> None:
        self.assertEqual(hook_io.render(hook_io.SILENT, "Stop"), "")

    @pytest.mark.req("REQ-31")
    def test_renders_a_block_with_its_reason(self) -> None:
        out = json.loads(hook_io.render(hook_io.block("fix it"), "Stop"))

        self.assertEqual(out, {"decision": "block", "reason": "fix it"})

    @pytest.mark.req("REQ-31")
    def test_renders_a_permission_decision_for_pre_tool_use(self) -> None:
        out = json.loads(hook_io.render(hook_io.deny("no"), "PreToolUse"))

        self.assertEqual(
            out,
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": "no",
                }
            },
        )

    @pytest.mark.req("REQ-31")
    def test_refuses_a_permission_decision_on_another_event(self) -> None:
        with pytest.raises(ValueError, match="PreToolUse answer"):
            hook_io.render(hook_io.ask("sure?"), "Stop")

    @pytest.mark.req("REQ-31")
    def test_renders_context_and_notice(self) -> None:
        out = json.loads(hook_io.render(Outcome(context="fact", notice="note"), "PostToolUse"))

        self.assertEqual(
            out,
            {
                "systemMessage": "note",
                "hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": "fact"},
            },
        )

    @pytest.mark.req("REQ-31")
    def test_clips_long_text_below_the_platform_cap(self) -> None:
        out = json.loads(hook_io.render(hook_io.block("x" * 20_000), "Stop"))

        self.assertEqual(len(out["reason"]), hook_io.MAX_TEXT)
        self.assertTrue(out["reason"].endswith(hook_io.CUT))

    @pytest.mark.req("REQ-31")
    def test_writes_ascii_only_json(self) -> None:
        self.assertTrue(hook_io.render(hook_io.block("ä"), "Stop").isascii())


class FailureReportTest(SpecTest):
    """One line, one format, no data from the input."""

    @pytest.mark.req("REQ-31")
    def test_formats_one_line_with_code_detail_and_fix(self) -> None:
        line = hook_io.failure_line("h", HookError("env-missing", "no folder", "Set it"))

        self.assertEqual(line, "h: env-missing: no folder. Set it.")

    @pytest.mark.req("REQ-31")
    def test_collapses_whitespace_and_cuts_at_five_hundred_characters(self) -> None:
        line = hook_io.failure_line("h", HookError("c", "a\n\nb " + "x" * 900))

        self.assertNotIn("\n", line)
        self.assertLessEqual(len(line), hook_io.MAX_MESSAGE)

    @pytest.mark.req("REQ-31")
    def test_reports_a_bug_by_type_and_place_only(self) -> None:
        try:
            raise RuntimeError("secret-value")
        except RuntimeError as caught:
            error = hook_io.diagnose(caught)

        self.assertEqual(error.code, "internal-error")
        self.assertRegex(error.detail, r"^RuntimeError at hook_io_test\.py:\d+$")
        self.assertNotIn("secret-value", error.detail)

    @pytest.mark.req("REQ-31")
    def test_passes_a_hook_error_through(self) -> None:
        error = HookError("tool-missing", "x cannot be started")

        self.assertIs(hook_io.diagnose(error), error)

    @pytest.mark.req("REQ-31")
    def test_keeps_a_traceback_in_a_private_file(self) -> None:
        try:
            raise RuntimeError("boom")
        except RuntimeError as caught:
            note = hook_io.keep_traceback("h", caught)

        path = Path(note.removeprefix("traceback in "))
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        path.unlink()

    @pytest.mark.req("REQ-31")
    def test_says_why_when_the_traceback_cannot_be_written(self) -> None:
        with mock.patch("tempfile.mkstemp", side_effect=PermissionError):
            note = hook_io.keep_traceback("h", RuntimeError("boom"))

        self.assertEqual(note, "traceback not written: PermissionError")


class RunTest(SpecTest):
    """`run` answers on stdout with exit 0, and reports any failure with the policy's exit code."""

    def answered(self, outcome: Outcome) -> Any:
        return lambda raw, env: outcome

    @pytest.mark.req("REQ-31")
    def test_exits_zero_with_the_rendered_answer(self) -> None:
        with mock.patch("sys.stdout") as out, mock.patch("sys.stdin") as stdin:
            stdin.buffer.read.return_value = b"{}"
            code = hook_io.run("h", "Stop", self.answered(hook_io.block("x")), "continue")

        self.assertEqual(code, 0)
        out.write.assert_called_once_with('{"decision": "block", "reason": "x"}\n')

    @pytest.mark.req("REQ-31")
    def test_exits_with_the_policy_code_on_failure(self) -> None:
        def broken(raw: str, env: Any) -> Outcome:
            raise HookError("env-missing", "x")

        for policy, code in (("block", 2), ("continue", 1)):
            with self.subTest(policy=policy), mock.patch("sys.stdin") as stdin, mock.patch("sys.stderr"):
                stdin.buffer.read.return_value = b"{}"
                self.assertEqual(hook_io.run("h", "Stop", broken, policy), code)  # type: ignore[arg-type]

    @pytest.mark.req("REQ-31")
    def test_decodes_odd_bytes_without_crashing(self) -> None:
        seen: list[str] = []

        def spy(raw: str, env: Any) -> Outcome:
            seen.append(raw)
            return hook_io.SILENT

        with mock.patch("sys.stdin") as stdin:
            stdin.buffer.read.return_value = b"\xff{}"
            self.assertEqual(hook_io.run("h", "Stop", spy, "continue"), 0)

        self.assertEqual(len(seen), 1)


class ToolTest(SpecTest):
    """Tools are found by a fixed name and run with an argument list, a deadline and no shell."""

    @pytest.mark.req("REQ-31")
    def test_finds_the_tool_in_the_project_venv_first(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tool = Path(tmp) / ".venv" / "bin" / "mytool"
            tool.parent.mkdir(parents=True)
            tool.write_text("#!/bin/sh\n")
            tool.chmod(0o700)

            self.assertEqual(hook_io.venv_tool("mytool", Path(tmp)), tool)

    @pytest.mark.req("REQ-31")
    def test_ignores_a_venv_file_that_is_not_executable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tool = Path(tmp) / ".venv" / "bin" / "mytool"
            tool.parent.mkdir(parents=True)
            tool.write_text("x")

            self.assertIsNone(hook_io.venv_tool("mytool", Path(tmp)))

    @pytest.mark.req("REQ-31")
    def test_finds_a_path_tool_by_its_absolute_path_outside_the_project(self) -> None:
        """The PATH variable holds a dot, so the tool name resolves against the current folder."""
        for found, wanted in (
            ("/usr/bin/mytool", Path("/usr/bin/mytool")),
            ("./mytool", None),
            ("/project/.venv/bin/mytool", None),
            (None, None),
        ):
            with self.subTest(found=found), mock.patch("shutil.which", return_value=found):
                self.assertEqual(hook_io.path_tool("mytool", Path("/project")), wanted)

    @pytest.mark.req("REQ-31")
    def test_lets_ruff_read_settings_only_from_the_project(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(hook_io.ruff_config(Path(tmp)), ("--isolated",))
            (Path(tmp) / "pyproject.toml").write_text("[tool.ruff]\n")
            self.assertEqual(hook_io.ruff_config(Path(tmp)), ())

    @pytest.mark.req("REQ-31")
    def test_names_a_tool_that_cannot_start(self) -> None:
        with pytest.raises(HookError) as caught:
            hook_io.run_tool(["/no/such/tool", "--secret"], Path(), 1)

        self.assertEqual((caught.value.code, caught.value.detail), ("tool-missing", "tool cannot be started"))

    @pytest.mark.req("REQ-31")
    def test_names_a_tool_that_ran_over_its_deadline(self) -> None:
        with pytest.raises(HookError) as caught:
            hook_io.run_tool(["/bin/sleep", "5"], Path(), 0.05)  # type: ignore[arg-type]

        self.assertEqual((caught.value.code, caught.value.detail), ("tool-timeout", "sleep ran over 0.05 s"))

    @pytest.mark.req("REQ-31")
    def test_returns_a_non_zero_exit_for_the_caller_to_judge(self) -> None:
        done = hook_io.run_tool(["/usr/bin/false"], Path(), 2)

        self.assertEqual(done.returncode, 1)


class ProjectRootTest(SpecTest):
    @pytest.mark.req("REQ-31")
    def test_is_the_variable_when_the_session_is_inside_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for cwd in ("", tmp, f"{tmp}/src"):
                with self.subTest(cwd=cwd):
                    self.assertEqual(hook_io.project_root(cwd, {"CLAUDE_PROJECT_DIR": tmp}), Path(tmp))

    @pytest.mark.req("REQ-31")
    def test_is_nothing_without_the_variable_or_outside_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for cwd, project in ((tmp, ""), (tmp, "/no/such"), ("", "."), ("/", tmp), (f"{tmp}/..", tmp), ("\0", tmp)):
                with self.subTest(cwd=cwd, project=project):
                    self.assertIsNone(hook_io.project_root(cwd, {"CLAUDE_PROJECT_DIR": project}))
            self.assertIsNone(hook_io.project_root(tmp, {}))


class InProcessRunTest(SpecTest):
    @pytest.mark.req("REQ-31")
    def test_the_runner_reports_stdout_as_parsed_json(self) -> None:
        def main(argv: list[str]) -> int:
            del argv
            print('{"a": 1}')
            return 0

        result = run_in_process(main, "{}")

        self.assertEqual((result.exit_code, result.stdout), (0, {"a": 1}))


load_tests = in_written_order(__name__)
