"""The spec of hook_cases.py: the runner gives a hook only what Claude Code gives it."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import pytest

from testing.hook_cases import ROOT, Case, HookCases, SpecTest, run_hook, stays_silent

ECHO = (
    "import json, os, sys\\n"
    "print(json.dumps({'env': sorted(os.environ), 'cwd': os.getcwd(), 'in': sys.stdin.read(),"
    " 'path': os.environ['PATH']}))\\n"
)


def echo_hook(folder: Path) -> Path:
    path = folder / "echo.py"
    path.write_text(ECHO.replace("\\n", "\n"), encoding="utf-8")
    return path


class RunnerTest(SpecTest):
    def run_echo(self, case: Case) -> dict[str, object]:
        with tempfile.TemporaryDirectory() as tmp:
            result = run_hook(echo_hook(Path(tmp)), case)
        assert isinstance(result.stdout, dict)
        return result.stdout

    @pytest.mark.req("REQ-31")
    def test_gives_the_hook_only_path_and_home_and_the_cases_variables(self) -> None:
        seen = self.run_echo(Case("stays silent", {}, stays_silent(), env={"MINE": "1"}))

        keys = {k for k in seen["env"] if not k.startswith(("LC_", "__CF"))}  # type: ignore[union-attr]
        self.assertEqual(keys, {"HOME", "MINE", "PATH"})

    @pytest.mark.req("REQ-31")
    def test_runs_in_an_empty_folder_with_an_empty_path(self) -> None:
        seen = self.run_echo(Case("stays silent", {}, stays_silent()))

        self.assertEqual(seen["cwd"], ROOT)
        self.assertTrue(str(seen["path"]).endswith(".empty-path"))

    @pytest.mark.req("REQ-31")
    def test_writes_the_temporary_folder_into_the_input_and_the_variables(self) -> None:
        seen = self.run_echo(Case("stays silent", {"cwd": ROOT}, stays_silent(), env={"HERE": ROOT}))

        self.assertEqual(json.loads(str(seen["in"]))["cwd"], ROOT)

    @pytest.mark.req("REQ-31")
    def test_rejects_a_case_name_that_does_not_start_with_its_verb(self) -> None:
        with pytest.raises(ValueError, match="must start with stays silent"):

            class Wrong(HookCases):
                hook = Path("x.py")
                cases = (Case("does nothing", {}, stays_silent()),)

    @pytest.mark.req("REQ-31")
    def test_runs_the_setup_commands_before_the_hook(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hook = Path(tmp) / "ls.py"
            hook.write_text("import os\nprint('{\"files\": %s}' % str(sorted(os.listdir('.'))).replace(\"'\", '\"'))\n")
            case = Case("stays silent", {}, stays_silent(), setup=((sys.executable, "-c", "open('made.txt', 'w')"),))

            result = run_hook(hook, case)

        assert isinstance(result.stdout, dict)
        self.assertIn("made.txt", result.stdout["files"])

    @pytest.mark.req("REQ-31")
    def test_reads_back_the_files_a_case_asks_for(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hook = Path(tmp) / "w.py"
            hook.write_text("open('a.txt', 'w').write('changed')\n")
            case = Case("stays silent", {}, stays_silent(), files={"a.txt": "old"}, after={"a.txt": ""})

            result = run_hook(hook, case)

        self.assertEqual(dict(result.files), {"a.txt": "changed"})
