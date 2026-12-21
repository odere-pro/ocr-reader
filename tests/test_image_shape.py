from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

pytestmark = pytest.mark.req("REQ-20")

ROOT = Path(__file__).resolve().parents[1]
PYTHON = "/opt/python/bin/python3.12"
PING = ["CMD", PYTHON, "-m", "adapters.sidecar", "--ping"]
SOCKET_DIR = "/run/ocr-sidecar"
SOCKET_GROUP = "10001"
SIDECAR_USER = "10002:10001"
CORE_USER = "65532:65532"
CORE_SERVICES = ("core", "mcp", "dash", "edge")
SOCKET_CLIENTS = ("core", "mcp")
SIDECAR_ONLY = ("ops/gateway", "adapters/models", "adapters/sidecar:wire.py")
CORE_ONLY = ("adapters/api", "adapters/mcp", "adapters/dashboard", "adapters/container", "adapters/readers")


def _stages() -> dict[str, list[str]]:
    stages: dict[str, list[str]] = {}
    name = ""
    for line in (ROOT / "Dockerfile").read_text().splitlines():
        if found := re.match(r"FROM (\S+) AS (\S+)", line):
            name = found[2]
            stages[name] = [found[1]]
        elif name:
            stages[name].append(line)
    return stages


def _pruned(target: str) -> set[str]:
    text = (ROOT / "Dockerfile").read_text()
    found = re.search(rf"\$PY /opt/{target} pyproject\.toml ([^\\&\n]+)", text)
    assert found, target
    return set(found[1].split())


def _compose() -> dict[str, Any]:
    return yaml.safe_load((ROOT / "compose.yaml").read_text())


def _service(name: str) -> dict[str, Any]:
    return _compose()["services"][name]


def _networks(name: str) -> dict[str, Any]:
    networks = _service(name)["networks"]
    return {n: _compose()["networks"][n] or {} for n in networks}


def test_core_and_sidecar_come_from_one_distroless_runtime():
    stages = _stages()

    assert stages["core"][0] == stages["sidecar"][0] == "runtime"
    assert stages["runtime"][0].startswith("gcr.io/distroless/")
    assert "USER 65532:65532" in stages["runtime"]
    assert f"USER {SIDECAR_USER}" in stages["sidecar"]
    assert "inspector" in stages


def test_the_core_holds_no_model_route_and_the_sidecar_no_surface():
    assert set(SIDECAR_ONLY) <= _pruned("core")
    assert set(CORE_ONLY) <= _pruned("sidecar")
    assert not set(SIDECAR_ONLY) & _pruned("sidecar")


def _prune() -> Any:
    spec = importlib.util.spec_from_file_location("prune", ROOT / "docker" / "prune.py")
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _site(root: Path) -> Path:
    for name in ("__init__.py", "wire.py", "serve.py", "tests/running.py"):
        (root / "adapters" / "sidecar" / name).parent.mkdir(parents=True, exist_ok=True)
        (root / "adapters" / "sidecar" / name).write_text("")
    (root / "adapters" / "models").mkdir()
    return root


def test_the_prune_keeps_the_named_files_of_a_folder_and_drops_whole_folders(tmp_path: Path):
    site = _site(tmp_path)

    _prune().prune_folder(site, "adapters/models")
    _prune().prune_folder(site, "adapters/sidecar:wire.py")

    assert not (site / "adapters" / "models").exists()
    assert sorted(p.name for p in (site / "adapters" / "sidecar").iterdir()) == ["__init__.py", "wire.py"]


def test_the_prune_stops_when_a_kept_file_is_missing(tmp_path: Path):
    with pytest.raises(SystemExit, match=r"gone\.py"):
        _prune().prune_folder(_site(tmp_path), "adapters/sidecar:gone.py")


def test_the_sidecar_image_holds_the_digest_record_and_pings_its_socket():
    sidecar = "\n".join(_stages()["sidecar"])

    assert "docs/compliance/models.yaml /docs/compliance/models.yaml" in sidecar
    assert '"-m", "adapters.sidecar", "--ping"' in sidecar
    assert "!docs/compliance/models.yaml" in (ROOT / ".dockerignore").read_text()


@pytest.mark.parametrize("name", [*CORE_SERVICES, "sidecar", "sidecar-eval", "inspector"])
def test_every_service_is_closed_and_limited(name: str):
    service = _service(name)

    assert service["read_only"] is True
    assert service["cap_drop"] == ["ALL"]
    assert service["security_opt"] == ["no-new-privileges:true"]
    assert service["user"] != "0"
    assert service["cpus"]
    assert service["mem_limit"]
    assert service["pids_limit"]


def test_the_sidecar_has_no_port_and_a_ping_health_check():
    sidecar = _service("sidecar")

    assert "ports" not in sidecar
    assert "expose" not in sidecar
    assert sidecar["healthcheck"]["test"] == PING
    assert sidecar["user"] == SIDECAR_USER
    assert sidecar["image"].startswith("ocr-reader-sidecar:")


def test_only_the_edge_publishes_and_only_on_loopback():
    services = _compose()["services"]

    assert [n for n, s in services.items() if "ports" in s] == ["edge"]
    assert all(p.startswith("127.0.0.1:") for p in services["edge"]["ports"])


@pytest.mark.parametrize("name", ["core", "mcp", "dash", "inspector"])
def test_a_core_service_has_no_route_out(name: str):
    assert all(n.get("internal") is True for n in _networks(name).values())


@pytest.mark.parametrize("name", ["sidecar", "sidecar-eval"])
def test_the_sidecar_is_the_route_out_to_the_host_model(name: str):
    sidecar = _service(name)

    assert all(not n.get("internal") for n in _networks(name).values())
    assert "host.docker.internal:host-gateway" in sidecar["extra_hosts"]


@pytest.mark.parametrize("name", SOCKET_CLIENTS)
def test_a_socket_client_waits_for_a_healthy_sidecar_and_shares_its_group(name: str):
    service = _service(name)

    assert service["depends_on"]["sidecar"]["condition"] == "service_healthy"
    assert SOCKET_GROUP in service["group_add"]
    assert f"sidecar-socket:{SOCKET_DIR}" in service["volumes"]
    assert service["environment"]["OCR_SIDECAR_SOCKET"] == f"{SOCKET_DIR}/sidecar.sock"
    assert service["user"] == CORE_USER


def test_the_socket_volume_is_for_the_sidecar_user_and_the_shared_group():
    options = _compose()["volumes"]["sidecar-socket"]["driver_opts"]["o"].split(",")

    assert {"mode=0770", "uid=10002", f"gid={SOCKET_GROUP}", "noexec", "nosuid", "nodev"} <= set(options)
    assert f"sidecar-socket:{SOCKET_DIR}" in _service("sidecar")["volumes"]


def test_the_router_key_reaches_only_the_eval_profile():
    for name, service in _compose()["services"].items():
        has_key = "ROUTER_API_KEY" in str(service.get("environment", ""))
        assert has_key == ("eval" in service.get("profiles", [])), name


def test_the_inspector_is_a_dev_profile_service():
    assert _service("inspector")["profiles"] == ["dev"]
