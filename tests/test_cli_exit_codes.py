"""`parse` maps a single-file failure to the ``ERROR_SPECS`` exit code, as `inspect` and `validate` do."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from adapters.cli.app import app as cli_app
from domain.errors import ERROR_SPECS


@pytest.mark.req("REQ-16")
def test_parse_empty_file_exits_with_spec_code(tmp_path: Path):
    f = tmp_path / "empty.csv"
    f.write_bytes(b"")
    result = CliRunner().invoke(cli_app, ["parse", str(f), "--out", str(tmp_path / "out")])
    assert result.exit_code == ERROR_SPECS["empty_file"].exit_code == 3
