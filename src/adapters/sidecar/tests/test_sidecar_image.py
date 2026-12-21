from __future__ import annotations

import subprocess
import sys
from dataclasses import fields
from importlib.metadata import packages_distributions
from pathlib import Path

import grimp
import pytest

from adapters.sidecar.run import with_data_dir, with_environment
from adapters.sidecar.settings import SidecarSettings
from domain.kernel.errors import ConfigurationError
from wiring import ReaderConfig

pytestmark = pytest.mark.req("REQ-28")

IMAGE_ADAPTERS = frozenset({"sidecar", "banks", "store", "models", "telemetry"})
IMAGE_ROOTS = frozenset({"adapters", "application", "domain", "ops", "security"})
SIDECAR_ONLY = frozenset({"profile"})


def _feature(module: str) -> str:
    parts = module.split(".")
    return f"{parts[0]}.{parts[1]}" if parts[0] == "adapters" and len(parts) > 1 else parts[0]


def _closure(graph: grimp.ImportGraph, start: str) -> set[str]:
    found: set[str] = set()
    todo = [m for m in graph.find_descendants(start) | {start} if ".tests" not in m]
    while todo:
        module = todo.pop()
        if module in found or ".tests" in module:
            continue
        found.add(module)
        todo += graph.find_modules_directly_imported_by(module)
    return found


def image_problems(closure: set[str]) -> list[str]:
    allowed = {f"adapters.{name}" for name in IMAGE_ADAPTERS} | (IMAGE_ROOTS - {"adapters"})
    features = {
        _feature(module) for module in closure if module.split(".")[0] in IMAGE_ROOTS | {"wiring", "ocr_reader"}
    }
    return sorted(feature for feature in features if feature not in allowed and feature != "adapters")


def test_the_sidecar_imports_only_what_its_image_holds() -> None:
    graph = grimp.build_graph(*sorted(IMAGE_ROOTS), "wiring", "ocr_reader")
    closure = _closure(graph, "adapters.sidecar")
    assert "adapters.models.local" in closure
    assert image_problems(closure) == []


def _image_server_distributions() -> set[str]:
    out = subprocess.run(
        ["uv", "export", "--frozen", "--no-hashes", "--no-emit-project", "--only-group", "image-server"],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    ).stdout
    names = (line.split("==")[0].strip() for line in out.splitlines() if "==" in line and not line.startswith("#"))
    return {name.lower().replace("_", "-") for name in names}


def missing_distributions(closure: set[str], installed: set[str]) -> list[str]:
    owners = packages_distributions()
    tops = {module.split(".")[0] for module in closure} - set(sys.stdlib_module_names) - IMAGE_ROOTS
    tops -= {"wiring", "ocr_reader", "__future__"}
    dists = {top: {d.lower().replace("_", "-") for d in owners.get(top, [top])} for top in tops}
    return sorted(top for top, names in dists.items() if not names & installed)


def test_each_library_the_sidecar_imports_is_in_its_image_group() -> None:
    graph = grimp.build_graph(*sorted(IMAGE_ROOTS), "wiring", "ocr_reader", include_external_packages=True)
    closure = _closure(graph, "adapters.sidecar")
    assert "yaml" in closure
    assert missing_distributions(closure, _image_server_distributions()) == []


def test_the_library_rule_finds_a_missing_package() -> None:
    assert missing_distributions({"yaml", "json", "adapters.sidecar"}, {"httpx"}) == ["yaml"]


def test_the_image_rule_finds_a_planted_import() -> None:
    assert image_problems({"adapters.sidecar.run", "adapters.readers.pdf", "wiring"}) == ["adapters.readers", "wiring"]


def test_the_settings_defaults_match_the_core_config() -> None:
    core = ReaderConfig()
    own = SidecarSettings()
    shared = [f.name for f in fields(SidecarSettings) if f.name not in SIDECAR_ONLY]
    assert {n: getattr(own, n) for n in shared} == {
        n: tuple(v) if isinstance(v := getattr(core, n), list) else v for n in shared
    }


def test_the_settings_read_a_shared_config_file(tmp_path: Path) -> None:
    path = tmp_path / "ocr-reader.toml"
    path.write_text('preset = "m1-32gb"\nmodel_timeout_s = 30.0\nrun_db = "~/runs.db"\n', encoding="utf-8")
    found = SidecarSettings.from_toml(path)
    assert found.model_timeout_s == 30.0
    assert found.run_db == Path("~/runs.db").expanduser()


@pytest.mark.parametrize("text", ['provider = "cloud"', "max_concurrent_model_calls = 0", "model_timeout_s = ["])
def test_bad_settings_raise_a_configuration_error(tmp_path: Path, text: str) -> None:
    path = tmp_path / "bad.toml"
    path.write_text(text + "\n", encoding="utf-8")
    with pytest.raises(ConfigurationError):
        SidecarSettings.from_toml(path)


def test_the_run_database_follows_the_data_dir_variable(tmp_path: Path) -> None:
    found = with_data_dir(SidecarSettings(), {"OCR_READER_DATA_DIR": str(tmp_path)})
    assert found.run_db == tmp_path / "ocr-reader.db"
    assert found.out_dir == tmp_path
    assert with_data_dir(SidecarSettings(run_db=Path("/x/runs.db")), {"OCR_READER_DATA_DIR": "/data"}).run_db == Path(
        "/x/runs.db"
    )


def test_with_the_data_dir_set_nothing_writes_under_the_working_folder() -> None:
    found = with_data_dir(SidecarSettings(), {"OCR_READER_DATA_DIR": "/data"})
    assert found.run_db is not None
    assert all(path.is_absolute() and path.is_relative_to("/data") for path in (found.out_dir, found.run_db))
    assert with_data_dir(SidecarSettings(), {}) == SidecarSettings()


def test_the_provider_variable_sets_the_sidecar_provider() -> None:
    assert with_environment(SidecarSettings(), {"OCR_READER_PROVIDER": "none"}).provider == "none"
    assert with_environment(SidecarSettings(), {}).provider == "ollama"


def test_with_no_provider_the_sidecar_skips_the_model_server_and_refuses_model_calls(tmp_path: Path) -> None:
    from adapters.sidecar.build import build_sidecar
    from adapters.sidecar.tests.running import exchange, running_sidecar
    from adapters.sidecar.tests.test_sidecar import HELLO_FRAME, PAGE, _codes
    from adapters.sidecar.wire import READY, VISION_OCR, request

    settings = SidecarSettings(provider="none", out_dir=tmp_path, run_db=tmp_path / "runs.db")
    sidecar = build_sidecar(settings, {})
    assert [check.name for check in sidecar.handlers.checks] == ["run_db"]
    with running_sidecar(sidecar.handlers) as path:
        found = exchange(path, HELLO_FRAME, request(READY), request(VISION_OCR, PAGE, b"png"))
    assert _codes(found) == ["ok", "ok", "model_unavailable"]
    for close in sidecar.closers:
        close()
