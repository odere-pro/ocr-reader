"""Module size: the kit lint `lint_size` holds 350 lines and complexity 10, from `[lints]` in devkit.toml."""

import tomllib
from pathlib import Path

import pytest
from devkit_lints import lint_size

ROOT = Path(__file__).resolve().parent.parent
MAX_LINES = tomllib.loads((ROOT / "devkit.toml").read_text(encoding="utf-8"))["lints"]["max_module_lines"]


@pytest.mark.req("REQ-28")
def test_every_module_is_within_the_size_limits(capsys: pytest.CaptureFixture[str]) -> None:
    code = lint_size.main(["--root", str(ROOT)])
    out = capsys.readouterr().out
    assert code == 0, out


@pytest.mark.req("REQ-28")
def test_a_module_over_350_lines_is_reported(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "devkit.toml").write_text((ROOT / "devkit.toml").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "big.py").write_text("x = 1\n" * 351, encoding="utf-8")
    (tmp_path / "ok.py").write_text("x = 1\n" * 350, encoding="utf-8")
    code = lint_size.main(["--root", str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 1
    assert "big.py: SZ-01 module has 351 lines (max 350)" in out
    assert "ok.py" not in out
