import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

CHECK_LINTS = ("lint.structure", "lint.code", "lint.context", "lint.layers", "lint.tests")

pytestmark = pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")


def _make_n(command: str, *args: str) -> subprocess.CompletedProcess[str]:
    make = shutil.which("make") or "make"
    found = subprocess.run(  # noqa: S603
        [make, "-n", *command.split(), *args], cwd=ROOT, capture_output=True, text=True, check=False
    )
    found.stdout = "".join(line for line in found.stdout.splitlines(keepends=True) if line.strip() != ":")
    return found


@pytest.mark.req("REQ-28")
def test_test_fast_dry_run_has_the_fast_flags() -> None:
    result = _make_n("test", "fast")
    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert "pytest" in out
    assert "-x" in out.split()
    assert "-n auto" in out
    assert "not slow and not model" in out
    assert "--lf" in out.split()
    assert "--ff" in out.split()
    assert "--cov" not in out


@pytest.mark.req("REQ-28")
def test_test_fast_is_phony() -> None:
    makefile = (ROOT / "Makefile").read_text()
    phony = re.search(r"^\.PHONY:(.*)$", makefile, re.MULTILINE)
    assert phony is not None
    assert "test.fast" in phony.group(1).split()


@pytest.mark.req("REQ-28")
@pytest.mark.parametrize(("args", "path"), [((), ".claude/skills/"), (("SKILL=ocr-map",), ".claude/skills/ocr-map")])
def test_test_skills_runs_the_skill_tests(args: tuple[str, ...], path: str) -> None:
    result = _make_n("test", "skills", *args)
    assert result.returncode == 0, result.stderr
    assert "pytest" in result.stdout
    assert result.stdout.split()[-1] == path


CORE_COV_MIN = 90
ADAPTER_COV_MIN = 92


@pytest.mark.req("REQ-28")
def test_coverage_gates_are_two_separate_thresholds() -> None:
    out = _make_n("test", "cov").stdout
    assert f"--include='src/domain/*,src/application/*' --fail-under={CORE_COV_MIN}" in out
    assert f"--fail-under={ADAPTER_COV_MIN}" in out
    assert "src/adapters/*" in out
    assert "src/wiring.py" in out


@pytest.mark.req("REQ-28")
def test_check_runs_the_structure_code_and_context_lints() -> None:
    makefile = (ROOT / "Makefile").read_text()
    assert re.search(rf"^check: test.all lint.all {' '.join(CHECK_LINTS)} ## ", makefile, re.MULTILINE)
    out = "".join(_make_n(name.replace(".", " ")).stdout for name in CHECK_LINTS)
    assert "devkit_lints.lint_structure" in out
    assert "devkit_lints.lint_code" in out
    assert "devkit_context check" in out
    assert "devkit_context validate $(git ls-files '*.md' ':!tests/cassettes' ':!tests/fixtures/eval/cassettes')" in out
    assert "devkit_regcheck" not in out
    assert "lint-imports" in out
    assert "devkit_lints.lint_tests" in out


def _route_lines() -> str:
    recipe = (ROOT / "Makefile").read_text().split("\neval.compare:", 1)[1].split("\n\n", 1)[0]
    lines = [
        line.strip().rstrip("\\").strip() for line in recipe.splitlines() if "route=" in line and "for m" not in line
    ]
    return " ".join(lines).replace("$$", "$")


@pytest.mark.req("REQ-28")
@pytest.mark.parametrize(
    ("model", "route"), [("replay", "replay"), ("openrouter/x", "openrouter"), ("qwen3.5:latest", "ollama")]
)
def test_eval_compare_labels_each_model_with_its_route(model: str, route: str) -> None:
    sh = shutil.which("sh") or "sh"
    script = f'm="$1"; {_route_lines()} printf %s "$route"'
    found = subprocess.run([sh, "-c", script, "sh", model], capture_output=True, text=True, check=True)  # noqa: S603
    assert found.stdout == route


@pytest.mark.req("REQ-28")
def test_pyproject_measures_all_of_src_and_sets_no_single_gate() -> None:
    cfg = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["coverage"]
    assert cfg["run"]["source"] == ["src"]
    assert "fail_under" not in cfg["report"]


@pytest.mark.req("REQ-28")
@pytest.mark.parametrize(("target", "runner"), [("test.all", "test.run"), ("test.qa", "test.qa")])
def test_test_and_qa_run_the_coverage_gate(target: str, runner: str) -> None:
    makefile = (ROOT / "Makefile").read_text()
    body = re.split(rf"\n{re.escape(target)}:.*\n", makefile, maxsplit=1)[1].split("\n\n", 1)[0]
    run = re.split(rf"\n{re.escape(runner)}:.*\n", makefile, maxsplit=1)[1].split("\n\n", 1)[0]
    assert "test.cov" in body
    assert "--cov-report=" in run


@pytest.mark.req("REQ-28")
def test_every_skill_with_tests_has_a_test_skills_command() -> None:
    skills = sorted({p.parents[1].name for p in (ROOT / ".claude" / "skills").glob("*/scripts/*_test.py")})
    assert skills
    for skill in skills:
        readme = (ROOT / ".claude" / "skills" / skill / "README.md").read_text()
        assert f"make test skills SKILL={skill}" in readme, f"{skill}/README.md has no test command"


@pytest.mark.req("REQ-21")
@pytest.mark.parametrize("target", ["start", "stop", "restart", "status"])
def test_server_targets_call_the_servers_command(target: str) -> None:
    result = _make_n(f"server {target}", "SERVERS=api dash")
    assert result.returncode == 0, result.stderr
    assert f"ocr-reader servers {target}" in result.stdout
    assert "api dash" in result.stdout


@pytest.mark.req("REQ-21")
def test_stop_passes_the_grace_period_and_clean_stops_first() -> None:
    assert "--grace 3" in _make_n("server", "stop", "GRACE=3").stdout
    clean = _make_n("server", "clean").stdout.splitlines()
    assert "servers stop" in clean[0]
    assert clean[-1] == "rm -rf out"


@pytest.mark.req("REQ-28")
def test_meta_target_defaults_to_the_limits() -> None:
    result = _make_n("dev", "meta")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().endswith("meta.py limits")


@pytest.mark.req("REQ-28")
def test_no_bench_target() -> None:
    makefile = (ROOT / "Makefile").read_text()
    make = shutil.which("make") or "make"
    assert subprocess.run([make, "-s", "bench"], cwd=ROOT, capture_output=True, check=False).returncode != 0  # noqa: S603
    assert not re.search(r"^bench\s*:", makefile, re.MULTILINE)
    assert "bench" not in makefile.split("\n", 1)[0].split()


def _makefiles() -> str:
    return "\n".join(p.read_text() for p in [ROOT / "Makefile", *sorted((ROOT / "mk").glob("*.mk"))])


GROUPS = ("app", "server", "dev", "test", "lint", "eval", "image")


def _commands() -> list[str]:
    makefile = _makefiles()
    phony = [t for line in re.findall(r"^\.PHONY:(.*)$", makefile, re.MULTILINE) for t in line.split()]
    return [t for t in phony if "." in t and not t.startswith("$")]


def _make_s(*args: str) -> subprocess.CompletedProcess[str]:
    make = shutil.which("make") or "make"
    return subprocess.run([make, "-s", *args], cwd=ROOT, capture_output=True, text=True, check=False)  # noqa: S603


@pytest.mark.req("REQ-28")
def test_every_command_is_in_one_group_with_one_help_line() -> None:
    makefile = _makefiles()
    listed: list[str] = []
    for group in GROUPS:
        out = _make_s(group, "help")
        assert out.returncode == 0, out.stderr
        assert out.stdout.startswith(f"Usage: make {group} <command>")
        rows = [
            line.split(None, 1)
            for line in out.stdout.splitlines()
            if line.startswith("  ") and not line.startswith("   ")
        ]
        commands = [
            r for r in rows if not r[0].startswith(("IN=", "FILE=", "CONFIG=", "PAGES=", "WIDE,", "DB=", "make"))
        ]
        assert all(len(r) == 2 for r in commands), group
        listed += [f"{group}.{r[0]}" for r in commands]
    for command in _commands():
        assert re.search(rf"^{re.escape(command)}:[^=\n]*## \S", makefile, re.MULTILINE), f"{command} has no ## help"
    assert sorted(listed) == sorted(c for c in _commands() if not c.endswith(".help"))


@pytest.mark.req("REQ-28")
def test_help_lists_each_group_with_its_commands() -> None:
    out = _make_s("help").stdout
    assert out.startswith("Usage: make <group> <command>")
    for group in GROUPS:
        assert re.search(rf"^  {group} +\S", out, re.MULTILINE), group
    assert _make_s().stdout == out


@pytest.mark.req("REQ-28")
@pytest.mark.parametrize("group", GROUPS)
def test_a_group_alone_shows_its_help(group: str) -> None:
    assert _make_s(group).stdout == _make_s(group, "help").stdout


@pytest.mark.req("REQ-28")
@pytest.mark.parametrize(
    ("args", "message"),
    [(("app", "foo"), "make app: no command 'foo'; see make app help"), (("parse",), "make: no target 'parse'")],
)
def test_a_wrong_command_or_an_old_name_stops_with_one_line(args: tuple[str, ...], message: str) -> None:
    found = _make_s(*args)
    assert found.returncode != 0
    assert found.stdout.startswith(message)


@pytest.mark.req("REQ-28")
@pytest.mark.parametrize(
    ("target", "script"),
    [("test changed", "select_tests.py --base main"), ("dev slice", "slices.py --base main")],
)
def test_change_targets_run_their_script_on_base(target: str, script: str) -> None:
    result = _make_n(target, "BASE=main")
    assert result.returncode == 0, result.stderr
    assert f".claude/skills/ocr-verify/scripts/{script}" in result.stdout


@pytest.mark.req("REQ-28")
def test_verify_changed_lints_the_changed_files_then_runs_their_tests() -> None:
    out = _make_n("dev", "verify", "BASE=main").stdout
    assert "select_tests.py --base main --kind python" in out
    assert out.index("ruff check") < out.index("test.changed BASE=main")


@pytest.mark.req("REQ-28")
def test_slice_check_report_only_flag() -> None:
    assert "--report" in _make_n("dev", "slice", "REPORT=1").stdout
    assert "--report" not in _make_n("dev", "slice").stdout


@pytest.mark.req("REQ-28")
def test_land_runs_check_before_it_moves_main_by_fast_forward_only() -> None:
    out = _make_n("dev", "land").stdout
    order = ["git diff --quiet HEAD", "make check", "lint-imports", "merge --ff-only"]
    assert [out.index(step) for step in order] == sorted(out.index(step) for step in order)
    assert "push" not in out


@pytest.mark.req("REQ-21")
def test_status_shows_the_containers_only_when_docker_runs() -> None:
    out = _make_n("server", "status").stdout
    assert "docker info" in out
    assert "docker compose ps" in out
    assert out.index("servers status") < out.index("docker compose ps")
