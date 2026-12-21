import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import typer.main

from adapters.cli.app import app

ROOT = Path(__file__).resolve().parent.parent

pytestmark = pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")

EVERY_VALUE = [
    "IN=samples/csv",
    "OUT=o",
    "FILE=samples/csv/sample.csv",
    "JOB=o/j",
    "ID=r",
    "CONFIG=c.toml",
    "MODEL=m",
    "EXPECTED=t.csv",
    "EXPECTED_SUFFIX=.t",
    "DIALECT=d",
    "PAGES=1",
    "CURRENCY=SEK",
    "TIMEOUT=9",
    "FORMAT=json",
    "DATES=day",
    "WIDE=1",
    "AGENTS=1",
    "LEARN=1",
    "FORCE_OCR=1",
    "CACHE=1",
    "SHARE_RUN=1",
    "M1=1",
    "DB=x.db",
    "PORT=9",
]

TARGETS = {
    "parse": ("parse",),
    "inspect": ("inspect",),
    "validate": ("validate",),
    "rebuild": ("rebuild",),
    "doctor": ("doctor",),
    "recipes": ("recipes", "list"),
    "recipe-show": ("recipes", "show"),
    "recipe-test": ("recipes", "test"),
    "share-runs": ("share-runs",),
    "dash": ("dash",),
}


def make_n(*args: str) -> str:
    make = shutil.which("make") or "make"
    found = subprocess.run([make, "-n", *args], cwd=ROOT, capture_output=True, text=True, check=False)  # noqa: S603
    assert found.returncode == 0, found.stderr
    return found.stdout


def run_line(*args: str) -> str:
    return next(line for line in make_n(*args).splitlines() if line.startswith("uv run ocr-reader"))


def cli_options(path: tuple[str, ...]) -> list[Any]:
    command: Any = typer.main.get_command(app)
    for name in path:
        command = command.commands[name]
    return [p for p in command.params if p.param_type_name == "option" and p.name != "help"]


@pytest.mark.req("REQ-28")
@pytest.mark.parametrize(
    ("target", "line"),
    [
        ("parse", 'uv run ocr-reader parse "samples/statements" --out "out"'),
        ("inspect", 'uv run ocr-reader inspect "samples/csv/sample.csv" --out "out"'),
        ("validate", 'uv run ocr-reader validate "samples/csv/sample.csv" --out "out"'),
        ("doctor", "uv run ocr-reader doctor"),
        ("recipes", "uv run ocr-reader recipes list"),
        ("recipe-test", "uv run ocr-reader recipes test"),
        ("share-runs", 'uv run ocr-reader share-runs --out "out"'),
        ("dash", "uv run ocr-reader dash"),
    ],
)
def test_the_shortest_form_runs_the_cli_with_its_own_defaults(target: str, line: str) -> None:
    assert run_line(target).strip() == line


@pytest.mark.req("REQ-28")
@pytest.mark.parametrize(
    ("args", "flags"),
    [
        (("CURRENCY=SEK",), '--currency "SEK"'),
        (("PAGES=1-3,7",), '--pages "1-3,7"'),
        (("LEARN=0",), "--no-learn"),
        (("LEARN=1",), "--learn"),
        (("AGENTS=0",), "--no-agents"),
        (("CACHE=1",), "--use-cache"),
        (("CACHE=0",), "--no-cache"),
        (("DATES=month",), "--month-first"),
        (("M1=1",), "--m1-32gb"),
        (("DIALECT=a b",), '--dialect "a" --dialect "b"'),
        (("MODEL=qwen3.5:9b",), '--model "qwen3.5:9b"'),
        (("ARGS=--wide",), "--wide"),
        (("OUT=~/ocr-out",), f'--out "{Path.home()}/ocr-out"'),
    ],
)
def test_each_parameter_reaches_its_cli_flag(args: tuple[str, ...], flags: str) -> None:
    assert flags in run_line("parse", *args)


@pytest.mark.req("REQ-28")
def test_an_unset_parameter_adds_no_flag_and_the_eval_model_stays_out() -> None:
    assert run_line("parse").split()[-1] == '"out"'
    assert "--model" not in run_line("parse")


@pytest.mark.req("REQ-28")
@pytest.mark.parametrize("target", sorted(TARGETS))
def test_every_cli_option_has_a_make_parameter(target: str) -> None:
    line = run_line(target, *EVERY_VALUE).split()
    missing = [o.opts[0] for o in cli_options(TARGETS[target]) if not set(o.opts + o.secondary_opts) & set(line)]
    assert missing == []


@pytest.mark.req("REQ-28")
@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("parse", "IN=/no/such/dir"), "make parse: IN=/no/such/dir does not exist"),
        (("rebuild", "OUT=/no/such/dir"), "make rebuild: no job folder in /no/such/dir"),
        (("recipe-show",), "make recipe-show: set ID=<recipe id>"),
    ],
)
def test_a_missing_input_stops_with_one_plain_line(args: tuple[str, ...], message: str) -> None:
    make = shutil.which("make") or "make"
    found = subprocess.run([make, "-s", *args], cwd=ROOT, capture_output=True, text=True, check=False)  # noqa: S603
    assert found.returncode != 0
    assert found.stdout.startswith(message)


@pytest.mark.req("REQ-28")
def test_rebuild_picks_the_newest_job_folder(tmp_path: Path) -> None:
    for name in ("old", "new"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "metadata.json").write_text("{}")
    (tmp_path / "run").mkdir()
    newer = (tmp_path / "old" / "metadata.json").stat().st_mtime + 10

    os.utime(tmp_path / "new" / "metadata.json", (newer, newer))
    assert f'rebuild "{tmp_path}/new"' in run_line("rebuild", f"OUT={tmp_path}")


@pytest.mark.req("REQ-28")
def test_try_checks_the_setup_then_parses_the_sample_against_its_truth() -> None:
    out = make_n("try")
    assert "ocr-reader doctor" in out
    assert "parse samples/csv/sample.csv" in out
    assert "--expected samples/csv/sample.standard.csv" in out


@pytest.mark.req("REQ-28")
def test_run_help_names_every_run_target_and_parameter() -> None:
    make = shutil.which("make") or "make"
    out = subprocess.run([make, "-s", "run-help"], cwd=ROOT, capture_output=True, text=True, check=True).stdout  # noqa: S603
    for target in (*TARGETS, "try", "cli-help"):
        assert f"make {target}" in out or f"| {target}" in out, target
    for name in {v.split("=")[0] for v in EVERY_VALUE} | {"ARGS"}:
        assert name in out, name


@pytest.mark.req("REQ-28")
def test_cli_help_shows_the_help_of_one_command() -> None:
    assert make_n("cli-help", "CMD=parse").strip() == "uv run ocr-reader parse --help"


@pytest.mark.req("REQ-28")
def test_own_statements_stay_out_of_git() -> None:
    git = shutil.which("git") or "git"
    ignored = subprocess.run([git, "check-ignore", "-q", "samples/statements/x.pdf"], cwd=ROOT, check=False)  # noqa: S603
    kept = subprocess.run([git, "check-ignore", "-q", "samples/csv/sample.csv"], cwd=ROOT, check=False)  # noqa: S603
    assert ignored.returncode == 0
    assert kept.returncode == 1
