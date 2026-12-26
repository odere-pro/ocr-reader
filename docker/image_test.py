from __future__ import annotations

import io
import json
import os
import re
import struct
import subprocess
import tarfile
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.waiting import wait_until

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "tests" / "corpus"
PYTHON = "/opt/python/bin/python3.12"
BASE = int(os.environ.get("OCR_READER_TEST_PORTS", "10000"))
PORTS = {"api": str(BASE + 8000), "mcp": str(BASE + 8090), "dash": str(BASE + 8770)}
INSPECTOR_PORT = str(BASE + 6274)
TAG = os.environ.get("OCR_READER_TAG", "latest")
PROJECT = "ocr-reader-test" if TAG == "latest" else f"ocr-reader-test-{TAG}"
WORKER, CORE, SIDECAR, INSPECTOR = (f"ocr-reader-{name}:{TAG}" for name in ("worker", "core", "sidecar", "inspector"))
os.environ.setdefault("OCR_READER_WORKER_IMAGE", WORKER)
NODE = "/nodejs/bin/node"
CANARY = "KANARIEFAGEL9876543210"
CSV = f"Date;Description;Amount;Balance\n2026-01-02;{CANARY};-1,00;9,00\n2026-01-03;TWO;-1,00;777,00\n".encode()
MAX_WORKER_MB, MAX_CORE_MB, MAX_SIDECAR_MB, MAX_INSPECTOR_MB = 135, 180, 180, 320
CORE_USER, SIDECAR_USER = "65532:65532", "10002:10001"
SERVICE = {"api": "core"}
MAX_READY_S, MAX_WARM_CSV_MS, MAX_WORKER_MEMORY_MB = 20.0, 250.0, 300.0
PROBE = (
    "import socket\n"
    "for host, port in (('1.1.1.1', 443), ('8.8.8.8', 53), ('host.docker.internal', 11434), ('192.168.65.254', 80)):\n"
    "    try:\n        socket.create_connection((host, port), timeout=3).close(); print('reached', host)\n"
    "    except OSError:\n        pass\n"
)


def docker(*args: str, check: bool = True, data: bytes | None = None, timeout: float = 120) -> str:
    done = subprocess.run(["docker", *args], input=data, capture_output=True, timeout=timeout, cwd=ROOT)
    if check and done.returncode:
        raise AssertionError(f"docker {args[0]} left {done.returncode}: {done.stderr.decode()[-600:]}")
    return (done.stdout + done.stderr).decode()


def compose(*args: str, **kwargs: Any) -> str:
    return docker("compose", "-p", PROJECT, "--profile", "dev", *args, **kwargs)


def frame(data: bytes = b"", **header: Any) -> bytes:
    raw = json.dumps({"protocol": 1, "id": "j1", "op": "parse", "size": len(data)} | header).encode()
    return struct.pack(">I", len(raw)) + raw + data


class Worker:
    def __init__(self, name: str = "") -> None:
        args = [str(ROOT / "docker" / "run-worker.sh"), *(["--name", name] if name else [])]
        pipe = subprocess.PIPE
        self.process = subprocess.Popen(args, stdin=pipe, stdout=pipe, stderr=pipe)

    def ask(self, data: bytes = b"", **header: Any) -> dict[str, Any]:
        assert self.process.stdin
        assert self.process.stdout
        self.process.stdin.write(frame(data, **header))
        self.process.stdin.flush()
        prefix = self.process.stdout.read(4)
        assert prefix, self.end()
        return json.loads(self.process.stdout.read(struct.unpack(">I", prefix)[0]))

    def end(self) -> tuple[int, str]:
        _, err = self.process.communicate(timeout=30)
        return self.process.returncode, err.decode()


@pytest.fixture(scope="module")
def worker() -> Iterator[Worker]:
    docker("rm", "-f", "ocr-worker-test", check=False)
    w = Worker("ocr-worker-test")
    yield w
    w.end()


@pytest.fixture(scope="module")
def stack() -> Iterator[None]:
    ports = PORTS | {"inspector": INSPECTOR_PORT}
    os.environ.update({f"OCR_READER_{k.upper()}_PORT": v for k, v in ports.items()})
    compose("down", "-v", check=False)
    compose("up", "-d", "--wait", "--wait-timeout", "120", timeout=180)
    yield
    compose("down", "-v")


def http(
    service: str, path: str, *, data: bytes | None = None, headers: dict[str, str] | None = None
) -> tuple[int, bytes]:
    request = urllib.request.Request(f"http://127.0.0.1:{PORTS[service]}{path}", data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=60) as reply:
            return reply.status, reply.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def upload(data: bytes, name: str) -> tuple[int, dict[str, Any]]:
    body = f'--B\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n\r\n'.encode() + data
    head = {"Content-Type": "multipart/form-data; boundary=B"}
    status, reply = http("api", "/v1/statements/parse", data=body + b"\r\n--B--\r\n", headers=head)
    return status, json.loads(reply)


@pytest.mark.req("REQ-20")
@pytest.mark.parametrize(
    ("image", "limit"),
    [(WORKER, MAX_WORKER_MB), (CORE, MAX_CORE_MB), (SIDECAR, MAX_SIDECAR_MB), (INSPECTOR, MAX_INSPECTOR_MB)],
)
def test_an_image_stays_small_and_holds_no_repository_data(image: str, limit: int):
    container = docker("create", image).strip()
    try:
        tar = subprocess.run(["docker", "export", container], capture_output=True, timeout=120, check=True).stdout
    finally:
        docker("rm", container)

    assert len(tar) / 2**20 < limit
    with tarfile.open(fileobj=io.BytesIO(tar)) as archive:
        names = archive.getnames()
    wrong = re.compile(r"(^|/)(corpus|samples|\.git|\.env|uv\.lock|pyproject\.toml|bin/(sh|bash|dash|apt|dpkg|pip3?))$")
    assert [n for n in names if wrong.search(n)] == []


@pytest.mark.req("REQ-20")
@pytest.mark.parametrize(
    ("image", "user"), [(WORKER, CORE_USER), (CORE, CORE_USER), (SIDECAR, SIDECAR_USER), (INSPECTOR, CORE_USER)]
)
def test_an_image_runs_as_nonroot_and_has_a_health_check(image: str, user: str):
    config = json.loads(docker("image", "inspect", image))[0]["Config"]

    assert config["User"] == user
    assert config["Healthcheck"]["Test"][0] == "CMD"


@pytest.mark.req("REQ-20")
def test_the_worker_image_holds_no_server_or_client():
    code = (
        "import importlib.util as u\n"
        "print([m for m in ('httpx','fastapi','uvicorn','mcp','typer','rich','adapters.api','adapters.mcp',"
        "'adapters.dashboard','adapters.models') if u.find_spec(m)])"
    )
    assert docker("run", "--rm", "--network", "none", "--entrypoint", PYTHON, WORKER, "-c", code).strip() == "[]"


@pytest.mark.req("REQ-20")
def test_the_worker_is_ready_soon_and_reads_every_digital_kind(worker: Worker):
    start = time.monotonic()
    assert worker.ask(op="hello")["ok"]
    assert time.monotonic() - start < MAX_READY_S

    for name in (
        "hb_export.csv",
        "statement.xlsx",
        "statement.ods",
        "html_export.xls",
        "digital.pdf",
        "fixed_width.txt",
    ):
        reply = worker.ask((CORPUS / name).read_bytes(), filename=name)
        assert (name, reply["metadata"]["status"]) == (name, "ok")


@pytest.mark.req("REQ-19")
def test_the_worker_image_answers_a_csv_reply(worker: Worker):
    reply = worker.ask((CORPUS / "hb_export.csv").read_bytes(), filename="hb_export.csv", options={"reply": "csv"})

    assert "csv" in reply
    assert "report" not in reply


@pytest.mark.req("REQ-13")
@pytest.mark.parametrize(
    ("name", "code"),
    [("scan_150dpi.png", "model_unavailable"), ("scan_150dpi.webp", "model_unavailable"),
     ("scan_multi.tiff", "model_unavailable"), ("protected.pdf", "encrypted_file")],
)  # fmt: skip
def test_what_the_worker_cannot_read_has_its_code(worker: Worker, name: str, code: str):
    assert worker.ask((CORPUS / name).read_bytes(), filename=name)["metadata"]["error_code"] == code


@pytest.mark.req("REQ-27")
def test_a_warm_parse_is_fast_and_memory_stays_bounded(worker: Worker):
    data = (CORPUS / "hb_export.csv").read_bytes()
    times = []
    for _ in range(10):
        start = time.monotonic()
        worker.ask(data, filename="a.csv")
        times.append((time.monotonic() - start) * 1000)
    used = docker("stats", "--no-stream", "--format", "{{.MemUsage}}", "ocr-worker-test").split("MiB")[0]

    print(f"warm csv: best {min(times):.0f} ms, memory {used} MiB")
    assert min(times) < MAX_WARM_CSV_MS
    assert float(used) < MAX_WORKER_MEMORY_MB


@pytest.mark.req("REQ-19")
def test_the_socket_worker_serves_one_connection_and_comes_back_clean():
    client = (
        "import json, socket, struct, sys, time\n"
        "def ask(tries=200):\n"
        "    for _ in range(tries):\n"
        "        s = socket.socket(socket.AF_UNIX)\n"
        "        try: s.connect('/run/reader/reader.sock'); break\n"
        "        except OSError: s.close(); time.sleep(0.1)\n"
        "    raw = json.dumps({'protocol': 1, 'id': 'j', 'op': 'hello', 'size': 0}).encode()\n"
        "    s.sendall(struct.pack('>I', len(raw)) + raw)\n"
        "    f = s.makefile('rb'); body = json.loads(f.read(struct.unpack('>I', f.read(4))[0])); s.close(); return body['ok']\n"
        "print(ask(), ask())\n"
    )
    base = ("compose", "-p", f"{PROJECT}-worker", "-f", str(ROOT / "compose.worker.yaml"))
    volume = f"reader-socket-{PROJECT}"
    os.environ["OCR_READER_SOCKET_VOLUME"] = volume
    docker(*base, "down", "-v", check=False)
    docker(*base, "up", "-d")
    try:
        out = docker("run", "--rm", "--network", "none", "--user", "10001:10001", "--group-add", "65532", "-v",
                     f"{volume}:/run/reader:ro", "--entrypoint", PYTHON, WORKER, "-c", client)  # fmt: skip
        name = docker(*base, "ps", "-q", "worker").strip()
        state = json.loads(docker("inspect", name))[0]
    finally:
        docker(*base, "down", "-v", check=False)

    assert out.split() == ["True", "True"]
    assert state["RestartCount"] >= 1
    assert state["HostConfig"]["NetworkMode"] == "none"
    assert state["HostConfig"]["ReadonlyRootfs"]


@pytest.mark.req("REQ-20")
def test_the_worker_container_is_closed(worker: Worker):
    worker.ask(op="hello")
    found = json.loads(docker("inspect", "ocr-worker-test"))[0]
    host = found["HostConfig"]

    assert (host["NetworkMode"], host["ReadonlyRootfs"], host["CapDrop"]) == ("none", True, ["ALL"])
    assert (found["Mounts"], host["Binds"], host["Privileged"], host["Init"]) == ([], None, False, True)
    assert host["SecurityOpt"] == ["no-new-privileges"]
    assert (host["PidsLimit"], host["Memory"], host["NanoCpus"]) == (64, 2**30, 2 * 10**9)
    assert host["LogConfig"]["Type"] == "none"
    assert docker("exec", "ocr-worker-test", PYTHON, "-S", "-m", "adapters.container", "health", "worker") == ""


@pytest.mark.req("REQ-23")
@pytest.mark.parametrize(
    "code",
    ["open('/app/x', 'w')", "open('/x', 'w')", "import os; os.setuid(0)", "import socket; socket.create_connection(('1.1.1.1', 443), 3)"],
    ids=["write_app", "write_root", "become_root", "network"],
)  # fmt: skip
def test_code_inside_the_worker_cannot_leave_it(worker: Worker, code: str):
    worker.ask(op="hello")

    assert "Error" in docker("exec", "ocr-worker-test", PYTHON, "-c", code, check=False)


@pytest.mark.req("REQ-14")
def test_nothing_of_a_job_stays_in_the_worker(worker: Worker):
    worker.ask(CSV, filename=f"{CANARY}.csv")
    code = "import os; print([os.path.join(d, n) for d, _, f in os.walk('/tmp') for n in f])"

    assert docker("exec", "ocr-worker-test", PYTHON, "-c", code).strip() == "['/tmp/alive']"


@pytest.mark.req("REQ-24")
def test_the_worker_says_nothing_about_a_document():
    w = Worker()
    w.ask(CSV, filename=f"{CANARY}.csv")
    w.ask(b"%PDF-1.7 " + CANARY.encode(), filename="b.pdf")

    code, err = w.end()
    assert (code, err) == (0, "ocr-reader worker: ready\n")


@pytest.mark.req("REQ-22")
def test_a_stuck_parser_is_killed_in_the_container():
    code = (
        "import ctypes, adapters.worker.serve as s\ns.KILL_GRACE_S = 0.2\n"
        "s._parse = lambda *a: ctypes.PyDLL(None).sleep(120)\nraise SystemExit(s.main())\n"
    )
    start = time.monotonic()
    done = subprocess.run(
        ["docker", "run", "--rm", "-i", "--init", "--network", "none", "--entrypoint", PYTHON, WORKER, "-c", code],
        input=frame(CSV, options={"timeout_s": 0.2}), capture_output=True, timeout=90,
    )  # fmt: skip

    assert done.returncode == 128 + 14
    assert time.monotonic() - start < 60


@pytest.mark.req("REQ-20")
def test_every_service_is_healthy_and_answers_on_loopback(stack: None):
    states = [json.loads(line) for line in compose("ps", "--format", "json").splitlines() if line.startswith("{")]

    assert {s["Service"]: s["Health"] for s in states} == dict.fromkeys(
        ("sidecar", "core", "mcp", "dash", "inspector", "edge"), "healthy"
    )
    published = {p["URL"] for s in states for p in s["Publishers"] if p["PublishedPort"]}
    assert published == {"127.0.0.1"}
    assert http("api", "/health/ready")[0] == http("dash", "/")[0] == http("dash", "/health")[0] == 200


@pytest.mark.req("REQ-17")
def test_swagger_is_served_whole_from_the_container(stack: None):
    status, page = http("api", "/docs")

    assert status == 200
    assert b"https://" not in page
    assert len(http("api", "/docs/swagger-ui-bundle.js")[1]) > 10**6
    assert "/v1/statements/parse" in json.loads(http("api", "/openapi.json")[1])["paths"]


def mcp(body: dict[str, Any], session: str = "", host: str = "") -> tuple[int, str, str]:
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    headers |= ({"Mcp-Session-Id": session} if session else {}) | ({"Host": host} if host else {})
    request = urllib.request.Request(f"http://127.0.0.1:{PORTS['mcp']}/mcp", json.dumps(body).encode(), headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:
            return reply.status, reply.headers.get("Mcp-Session-Id", ""), reply.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, "", ""


INITIALIZE = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
    "protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}  # fmt: skip


@pytest.mark.req("REQ-18")
def test_mcp_lists_its_tools(stack: None):
    _, session, _ = mcp(INITIALIZE)
    mcp({"jsonrpc": "2.0", "method": "notifications/initialized"}, session)
    _, _, reply = mcp({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, session)

    names = {t["name"] for t in json.loads(reply.split("data: ", 1)[1])["result"]["tools"]}
    assert names == {"inspect_statement", "parse_statement", "get_statement_transactions", "validate_statement_csv"}


@pytest.mark.req("REQ-18")
def test_mcp_over_stdio_is_not_lost(stack: None):
    code = (
        "from adapters.container.run import container_config as c\nfrom adapters.mcp.core import run_server, server_for\n"
        "run_server(server_for(c(), []), 'stdio')\n"
    )
    reply = docker(
        *("run", "--rm", "-i", "--network", "none", "--entrypoint", PYTHON, CORE, "-c", code),
        data=(json.dumps(INITIALIZE) + "\n").encode(),
    )
    assert '"serverInfo"' in reply


@pytest.mark.req("REQ-20")
@pytest.mark.parametrize("service", ["api", "dash"])
def test_another_host_name_is_refused(stack: None, service: str):
    assert http(service, "/", headers={"Host": "evil.example"})[0] == 421
    assert mcp(INITIALIZE, host="evil.example")[0] == 421


@pytest.mark.req("REQ-23")
@pytest.mark.parametrize("service", ["api", "mcp", "dash"])
def test_a_server_reaches_nothing_outside_or_beside_it(stack: None, service: str):
    others = [s for s in PORTS if s != service]
    beside = f"for host in {others!r}:\n    try:\n        socket.getaddrinfo(host, 80); print('sees', host)\n    except OSError:\n        pass\n"

    through = (
        "for port in (8000, 8090, 8770, 6274):\n    try:\n        socket.create_connection(('edge', port), 2); print('edge', port)\n"
        "    except OSError:\n        pass\n"
    )
    assert compose("exec", "-T", SERVICE.get(service, service), PYTHON, "-c", PROBE + beside + through) == ""


def networks(service: str) -> list[bool]:
    found = json.loads(docker("inspect", compose("ps", "-q", service).strip()))[0]
    names = list(found["NetworkSettings"]["Networks"])
    return [json.loads(docker("network", "inspect", name))[0]["Internal"] for name in names]


@pytest.mark.req("REQ-23")
def test_the_core_has_no_route_out_and_the_sidecar_has_one(stack: None):
    assert all(networks("core"))
    assert networks("sidecar") == [False]


SIDECAR_PING = (
    "import socket\nfrom ops.frames import Frame, FramesConfig, read_frame, write_frame\n"
    "conn, config = socket.socket(socket.AF_UNIX), FramesConfig()\n"
    "try:\n    conn.connect('/run/ocr-sidecar/sidecar.sock')\n"
    "except OSError as exc:\n    print(type(exc).__name__); raise SystemExit\n"
    "f = conn.makefile('rwb')\n"
    "for op in ('hello', 'ping'):\n"
    "    write_frame(f, Frame({'op': op, 'body': {}}), config); f.flush(); print(read_frame(f, config).header['ok'])\n"
)
OTHER_USER = "20000:20000"


@pytest.mark.req("REQ-23")
def test_only_a_client_in_the_socket_group_can_ping_the_sidecar(stack: None):
    other = docker(
        *("run", "--rm", "--network", "none", "--read-only", "--cap-drop", "ALL", "--user", OTHER_USER),
        *("-v", f"{PROJECT}_sidecar-socket:/run/ocr-sidecar:ro", "--entrypoint", PYTHON, CORE, "-c", SIDECAR_PING),
    )

    assert other.split() == ["PermissionError"]
    assert compose("exec", "-T", "core", PYTHON, "-c", SIDECAR_PING).split() == ["True", "True"]


def png() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (60, 40), "white").save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.req("REQ-28")
def test_a_parse_goes_through_the_sidecar_and_a_stopped_sidecar_gives_a_code(stack: None):
    status, reply = upload((CORPUS / "hb_export.csv").read_bytes(), "a.csv")
    assert (status, reply["status"]) == (200, "ok")
    assert http("api", f"/v1/runs/{reply['run_id']}")[0] == 200
    compose("stop", "sidecar", timeout=60)
    try:
        start = time.monotonic()
        status, reply = upload(png(), "p.png")
        assert status != 200
        assert (reply["status"], reply["error_code"]) == ("failed", "model_unavailable")
        assert time.monotonic() - start < MAX_READY_S
    finally:
        compose("start", "sidecar", timeout=120)
        compose("up", "-d", "--wait", "--wait-timeout", "120", timeout=180)


@pytest.mark.req("REQ-20")
@pytest.mark.parametrize("service", ["sidecar", "core", "mcp", "dash", "inspector", "edge"])
def test_a_server_container_is_closed(stack: None, service: str):
    found = json.loads(docker("inspect", compose("ps", "-q", service).strip()))[0]
    host = found["HostConfig"]

    assert (host["ReadonlyRootfs"], host["CapDrop"], host["Privileged"]) == (True, ["ALL"], False)
    assert found["Config"]["User"] == (SIDECAR_USER if service == "sidecar" else CORE_USER)
    assert host["SecurityOpt"] == ["no-new-privileges:true"]
    volumes = {
        "edge": [],
        "dash": ["/control", "/run/ocr-sidecar"],
        "inspector": ["/control"],
        "sidecar": ["/data", "/run/ocr-sidecar"],
    }
    assert sorted(m["Destination"] for m in found["Mounts"]) == volumes.get(service, ["/run/ocr-sidecar"])
    assert bool(host["PortBindings"]) == (service == "edge")


def inspector(path: str = "/", **headers: str) -> tuple[int, str]:
    request = urllib.request.Request(f"http://127.0.0.1:{INSPECTOR_PORT}{path}", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=10) as reply:
            return reply.status, reply.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, ""
    except OSError:
        return 0, ""


def switch() -> dict[str, Any]:
    return json.loads(http("dash", "/api/inspector")[1])


def click(path: str) -> int:
    token = switch()["csrf"]
    headers = {"Origin": f"http://127.0.0.1:{PORTS['dash']}", "Content-Type": "application/x-www-form-urlencoded"}
    return http("dash", path, data=f"csrf={token}".encode(), headers=headers)[0]


def wait_for(*states: str) -> bool:
    for _ in range(80):
        if switch()["state"] in states:
            return True
        time.sleep(0.5)  # lint-tests: ok polls a real container
    raise AssertionError(f"never: {states}; {compose('logs', 'inspector')}")


REACH = (
    "import net from 'node:net'; import fs from 'node:fs';"
    "const all=[['api',8000],['dash',8770],['edge',8770],['edge',6274],['1.1.1.1',443],['8.8.8.8',53],"
    "['host.docker.internal',11434],['mcp',8090]];"
    "for(const [h,p] of all) await new Promise(r=>{const s=net.connect({host:h,port:p,timeout:2000});"
    "const end=(t)=>{if(t)console.log(t);s.destroy();r()};"
    "s.on('connect',()=>end(h)).on('error',()=>end()).on('timeout',()=>end())});"
    "if(fs.existsSync('/data')) console.log('data');"
)


def turn_on() -> str:
    for _ in range(80):
        if switch()["state"] == "off":
            click("/inspector/on")
        if token := re.search(r'TOKEN__ = "(\w{32,})"', inspector()[1]):
            wait_for("on")
            return token[1]
        time.sleep(0.5)  # lint-tests: ok polls a real container
    raise AssertionError(f"never on; {compose('logs', 'inspector')}")


@pytest.mark.req("REQ-20")
def test_the_inspector_starts_with_the_stack_and_the_dashboard_turns_it_off(stack: None):
    wait_for("on")
    status, body = inspector()
    token = re.search(r'TOKEN__ = "(\w{32,})"', body)
    assert status == 200
    assert token
    auth = {"x-mcp-remote-auth": f"Bearer {token[1]}"}
    assert json.loads(inspector("/api/config", **auth)[1])["defaultServerUrl"] == "http://mcp:8090/mcp"
    assert inspector("/api/config")[0] == 401
    assert inspector("/api/config", **{"x-mcp-remote-auth": "Bearer " + "0" * 64})[0] == 401
    assert inspector("/api/config", Origin="http://evil.example", **auth)[0] == 403
    assert inspector("/", Host="evil.example")[0] == 403
    assert token[1] not in compose("logs")
    assert token[1] not in http("dash", "/api/inspector")[1].decode()

    assert compose("exec", "-T", "inspector", NODE, "--input-type=module", "-e", REACH).split() == ["mcp"]

    assert click("/inspector/off") == 200
    wait_for("off")
    assert inspector()[0] == 0


@pytest.mark.req("REQ-20")
def test_turning_off_ends_what_the_inspector_started(stack: None):
    turn_on()
    listen = "require('net').createServer().listen(6299, '0.0.0.0'); setTimeout(() => {}, 1e9)"
    escape = f"require('child_process').spawn(process.execPath, ['-e', {json.dumps(listen)}], {{detached: true, stdio: 'ignore'}}).unref()"
    compose("exec", "-T", "inspector", NODE, "-e", escape)
    up = "require('net').connect(6299, '127.0.0.1').on('connect', () => {console.log('up'); process.exit()}).on('error', () => {})"
    assert wait_until(lambda: compose("exec", "-T", "inspector", NODE, "-e", up).strip() == "up", 10, poll_s=0.5)
    click("/inspector/off")
    wait_for("off")
    assert compose("exec", "-T", "inspector", NODE, "-e", up).strip() == ""


@pytest.mark.req("REQ-20")
def test_the_shared_folder_is_small_and_a_planted_folder_goes_at_a_restart(stack: None):
    fill = "try{require('fs').writeFileSync('/control/x', Buffer.alloc(5e6))}catch(e){console.log(e.code)}"
    assert compose("exec", "-T", "inspector", NODE, "-e", fill).strip() == "ENOSPC"
    plant = "const f=require('fs');f.rmSync('/control/inspector.json');f.mkdirSync('/control/inspector.json/a',{recursive:true})"
    compose("exec", "-T", "inspector", NODE, "-e", plant)
    compose("restart", "inspector", timeout=120)
    wait_for("on")


@pytest.mark.req("REQ-20")
def test_a_planted_pipe_does_not_hang_the_switch(stack: None):
    turn_on()
    plant = (
        "const n=require('net'),f=require('fs');"
        "f.rmSync('/control/inspector.json');n.createServer().listen('/control/inspector.json',()=>process.exit())"
    )
    compose("exec", "-T", "inspector", NODE, "-e", plant)
    assert wait_for("on", "off")
    turn_on()


@pytest.mark.req("REQ-20")
def test_a_restart_gives_a_new_token_and_keeps_it_off_when_it_was_turned_off(stack: None):
    tokens = []
    for _ in range(2):
        tokens.append(turn_on())
        compose("restart", "inspector", timeout=120)
    assert len({*tokens, turn_on()}) == 3
    click("/inspector/off")
    wait_for("off")
    compose("restart", "inspector", timeout=120)
    wait_for("off")
    assert inspector()[0] == 0
    turn_on()


@pytest.mark.req("REQ-18")
def test_mcp_answers_the_inspector_and_no_other_name(stack: None):
    assert mcp(INITIALIZE, host="mcp:8090")[0] == 200
    assert mcp(INITIALIZE, host="mcp:8091")[0] == mcp(INITIALIZE, host="mcp.evil.example:8090")[0] == 421


@pytest.mark.req("REQ-20")
def test_parse_dashboard_logs_and_worker_runs_work_together(stack: None):
    status, reply = upload((CORPUS / "statement.xlsx").read_bytes(), "a.xlsx")
    assert (status, reply["status"]) == (200, "ok")
    w = Worker()
    meta = w.ask((CORPUS / "hb_export.csv").read_bytes(), filename="b.csv")["metadata"] | {"interface": "worker"}
    w.end()
    assert http("api", "/v1/runs", data=json.dumps(meta).encode())[0] == 201

    assert b'"worker"' in http("dash", "/api/metrics")[1]
    page = http("dash", "/api/overview")[1].decode()
    assert reply["run_id"] in page
    assert meta["run_id"] in page
    assert "log.uvicorn" in http("dash", "/api/logs")[1].decode()


@pytest.mark.req("REQ-24")
def test_no_document_content_is_kept_or_logged(stack: None):
    upload(CSV, f"{CANARY}.csv")
    upload(b"%PDF-1.7 " + CANARY.encode(), "b.pdf")
    time.sleep(1)  # lint-tests: ok the dashboard stores uploads in the background and shows no done signal
    code = "import pathlib, sys; sys.stdout.write(''.join(p.read_bytes().decode('latin-1') for p in pathlib.Path('/data').iterdir()))"
    stored = compose("exec", "-T", "sidecar", PYTHON, "-c", code)

    assert "parse_errors" in stored
    assert CANARY not in stored
    assert CANARY[-10:] not in stored
    assert CANARY not in compose("logs")


@pytest.mark.req("REQ-20")
def test_the_run_log_survives_a_restart_and_job_files_do_not(stack: None):
    status, reply = upload((CORPUS / "hb_export.csv").read_bytes(), "a.csv")
    assert status == 200
    compose("restart", "core", timeout=120)
    for _ in range(60):
        if http_ready():
            break
        time.sleep(1)  # lint-tests: ok polls a real container

    assert http("api", f"/v1/runs/{reply['run_id']}")[0] == 200
    assert http("api", f"/v1/jobs/{reply['job_id']}/transactions")[0] == 404


def http_ready() -> bool:
    try:
        return http("api", "/health/ready")[0] == 200
    except OSError:
        return False


@pytest.mark.req("REQ-21")
def test_a_lost_database_makes_the_servers_unhealthy(stack: None):
    code = "import os, pathlib; [p.unlink() for p in pathlib.Path('/data').iterdir()]; os.mkdir('/data/ocr-reader.db')"
    compose("exec", "-T", "sidecar", PYTHON, "-c", code)

    assert http("dash", "/health")[0] == 503
    assert http("dash", "/api/overview")[0] == 503
    assert http("dash", "/")[0] == 200
    assert http("api", "/health/ready")[0] == 503
