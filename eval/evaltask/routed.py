from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import Any

import yaml

from adapters.sidecar.run import CONFIG_ENV, EXIT_OK, ping
from adapters.sidecar.wire import SOCKET_ENV
from adapters.sidecar_client import SidecarLanguageModel, SidecarLink, SidecarVisionOCR

ROOT = Path(__file__).resolve().parents[2]
MODELS_FILE = ROOT / "docs" / "compliance" / "models.yaml"
EVAL_USE = "eval"
START_LIMIT_S = 30.0
POLL_S = 0.1

SidecarStarter = Callable[[Path], AbstractContextManager[Path]]


def eval_model(name: str, path: Path = MODELS_FILE) -> str | None:
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    model = (data.get("models") or {}).get(name) or {}
    route = (data.get("routes") or {}).get(model.get("route")) or {}
    return str(model["id"]) if route.get("use") == EVAL_USE else None


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _wait(path: Path, process: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + START_LIMIT_S
    while ping(path) != EXIT_OK:
        if process.poll() is not None or time.monotonic() > deadline:
            raise RuntimeError("the eval sidecar did not start")
        time.sleep(POLL_S)


@contextmanager
def sidecar_process(folder: Path) -> Iterator[Path]:
    config = folder / "sidecar.toml"
    config.write_text(f'profile = "eval"\nout_dir = "{folder / "sidecar"}"\n', encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="sc") as short:
        socket_path = Path(short) / "s.sock"
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), SOCKET_ENV: str(socket_path), CONFIG_ENV: str(config)}
        command = [sys.executable, "-m", "adapters.sidecar"]
        process = subprocess.Popen(command, env=env, stderr=subprocess.DEVNULL)  # noqa: S603
        try:
            _wait(socket_path, process)
            yield socket_path
        finally:
            process.terminate()
            process.wait(START_LIMIT_S)


class RoutedModels:
    def __init__(self, socket_path: Path) -> None:
        link = SidecarLink(socket_path)
        self.ocr, self.llm = SidecarVisionOCR(link), SidecarLanguageModel(link)

    def point_at(self, path: Path) -> None:
        self.ocr.input_sha256 = self.llm.input_sha256 = file_sha256(path)
