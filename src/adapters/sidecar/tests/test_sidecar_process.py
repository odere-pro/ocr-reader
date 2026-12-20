from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from adapters.sidecar.run import main

pytestmark = pytest.mark.req("REQ-28")

ROOT = Path(__file__).resolve().parents[4]
START_LIMIT_S = 30.0
STOP_LIMIT_S = 10.0


def _config(folder: Path) -> Path:
    path = folder / "sidecar.toml"
    path.write_text(f'out_dir = "{folder / "out"}"\nverify_model_server = false\n', encoding="utf-8")
    return path


def test_the_entry_point_serves_a_ping_and_stops_on_sigterm(monkeypatch: pytest.MonkeyPatch) -> None:
    with tempfile.TemporaryDirectory(prefix="sc") as name:
        folder = Path(name)
        socket_path = folder / "s.sock"
        env = {
            **os.environ,
            "PYTHONPATH": str(ROOT / "src"),
            "OCR_SIDECAR_SOCKET": str(socket_path),
            "OCR_READER_CONFIG": str(_config(folder)),
        }
        process = subprocess.Popen(
            [sys.executable, "-m", "adapters.sidecar"], stderr=subprocess.PIPE, env=env, cwd=folder
        )
        try:
            assert process.stderr is not None
            assert b"ready" in process.stderr.readline()
            monkeypatch.setenv("OCR_SIDECAR_SOCKET", str(socket_path))
            assert main(["--ping"]) == 0
            process.send_signal(signal.SIGTERM)
            assert process.wait(STOP_LIMIT_S) == 0
            assert not socket_path.exists()
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(START_LIMIT_S)
