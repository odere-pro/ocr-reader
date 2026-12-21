from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from adapters.cli.app import app as cli_app
from adapters.cli.exits import EXIT_CODES
from domain.kernel.errors import Code


@pytest.mark.req("REQ-16")
def test_parse_empty_file_exits_with_spec_code(tmp_path: Path):
    f = tmp_path / "empty.csv"
    f.write_bytes(b"")
    result = CliRunner().invoke(cli_app, ["parse", str(f), "--out", str(tmp_path / "out")])
    assert result.exit_code == EXIT_CODES[Code.EMPTY_FILE] == 3
