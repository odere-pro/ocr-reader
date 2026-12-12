"""The Makefile exposes a fast test loop and no benchmark target."""

import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

pytestmark = pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")


def _make_n(*targets: str) -> subprocess.CompletedProcess[str]:
    make = shutil.which("make") or "make"
    return subprocess.run(  # noqa: S603
        [make, "-n", *targets], cwd=ROOT, capture_output=True, text=True, check=False
    )


@pytest.mark.req("REQ-28")
def test_test_fast_dry_run_has_the_fast_flags() -> None:
    result = _make_n("test-fast")
    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert "pytest" in out
    assert "-x" in out.split()
    assert "-n auto" in out
    assert "not slow and not model" in out
    assert "--cov" not in out


@pytest.mark.req("REQ-28")
def test_test_fast_is_phony() -> None:
    makefile = (ROOT / "Makefile").read_text()
    phony = re.search(r"^\.PHONY:(.*)$", makefile, re.MULTILINE)
    assert phony is not None
    assert "test-fast" in phony.group(1).split()


@pytest.mark.req("REQ-28")
@pytest.mark.parametrize(("args", "path"), [((), ".claude/skills/"), (("SKILL=ocr-map",), ".claude/skills/ocr-map")])
def test_test_skills_runs_the_skill_tests(args: tuple[str, ...], path: str) -> None:
    result = _make_n("test-skills", *args)
    assert result.returncode == 0, result.stderr
    assert "pytest" in result.stdout
    assert result.stdout.split()[-1] == path


CORE_COV_MIN = 90
"""Domain + application."""
ADAPTER_COV_MIN = 92
"""Adapters, security.py, wiring.py, ocr_reader.py; measured 94."""


@pytest.mark.req("REQ-28")
def test_coverage_gates_are_two_separate_thresholds() -> None:
    out = _make_n("cov-gate").stdout
    assert f"--include='src/domain/*,src/application/*' --fail-under={CORE_COV_MIN}" in out
    assert f"--fail-under={ADAPTER_COV_MIN}" in out
    assert "src/adapters/*" in out
    assert "src/wiring.py" in out


@pytest.mark.req("REQ-28")
def test_pyproject_measures_all_of_src_and_sets_no_single_gate() -> None:
    """A bare `pytest --cov` must not gate on a blended total."""
    cfg = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["coverage"]
    assert cfg["run"]["source"] == ["src"]
    assert "fail_under" not in cfg["report"]


@pytest.mark.req("REQ-28")
@pytest.mark.parametrize("target", ["test", "qa"])
def test_test_and_qa_run_the_coverage_gate(target: str) -> None:
    makefile = (ROOT / "Makefile").read_text()
    body = makefile.split(f"\n{target}:\n", 1)[1].split("\n\n", 1)[0]
    assert "cov-gate" in body
    assert "--cov-report=" in body


@pytest.mark.req("REQ-28")
def test_every_skill_with_tests_has_a_test_skills_command() -> None:
    skills = sorted({p.parents[1].name for p in (ROOT / ".claude" / "skills").glob("*/scripts/*_test.py")})
    assert skills
    for skill in skills:
        readme = (ROOT / ".claude" / "skills" / skill / "README.md").read_text()
        assert f"make test-skills SKILL={skill}" in readme, f"{skill}/README.md has no test command"


@pytest.mark.req("REQ-21")
@pytest.mark.parametrize("target", ["start", "stop", "restart", "status"])
def test_server_targets_call_the_servers_command(target: str) -> None:
    result = _make_n(target, "SERVERS=api dash")
    assert result.returncode == 0, result.stderr
    assert f"ocr-reader servers {target}" in result.stdout
    assert "api dash" in result.stdout


@pytest.mark.req("REQ-21")
def test_stop_passes_the_grace_period_and_clean_stops_first() -> None:
    assert "--grace 3" in _make_n("stop", "GRACE=3").stdout
    clean = _make_n("clean").stdout.splitlines()
    assert "servers stop" in clean[0]
    assert clean[-1] == "rm -rf out"


@pytest.mark.req("REQ-28")
def test_meta_target_defaults_to_the_limits() -> None:
    result = _make_n("meta")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().endswith("meta.py limits")


@pytest.mark.req("REQ-28")
def test_no_bench_target() -> None:
    makefile = (ROOT / "Makefile").read_text()
    assert _make_n("bench").returncode != 0
    assert not re.search(r"^bench\s*:", makefile, re.MULTILINE)
    assert "bench" not in makefile.split("\n", 1)[0].split()
