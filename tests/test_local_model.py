"""A model that runs on another server is refused: by its name, and by what the model server says about it."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from typer.testing import CliRunner

from adapters.cli.app import app as cli_app
from adapters.models import OllamaProvider, OpenAICompatProvider, ProviderError, check
from adapters.models.local import LocalLanguageModel, LocalVisionOCR
from application.model_calls import ModelCall, timed
from application.parse_options import checked_options
from application.ports import PageImage, ParseOptions, ParseRequest
from domain.errors import ERROR_SPECS, ConfigurationError, ModelCallFailed
from domain.local_model import is_cloud_model
from wiring import ReaderConfig, build_service

from .test_use_case import FakeOCR, _png

URL = "http://127.0.0.1:11434"
CLOUD = [
    "gpt-oss:cloud",
    "gpt-oss:120b-cloud",
    "Qwen3:CLOUD",
    "x:8B-Cloud",
    "x: cloud ",
    " ns/x:y-cloud\n",
    "h:1/x:cloud",
]
LOCAL = ["qwen3.5:latest", "my-cloud", "cloud", "cloud:latest", "ns-cloud/x", "host:5000/my-cloud", "x:cloudy", ""]
REMOTE = {"remote_model": "gpt-oss:120b", "remote_host": "https://ollama.com:443"}
EXIT = ERROR_SPECS["configuration"].exit_code
Show = Callable[[], httpx.Response]


# ------------------------------------------------------------------ the name


@pytest.mark.req("REQ-23")
@pytest.mark.parametrize("name", CLOUD)
def test_a_cloud_tag_is_refused_everywhere_a_name_enters(name: str):
    assert is_cloud_model(name)
    for enter in (
        lambda: ReaderConfig(model=name),
        lambda: ReaderConfig.m1_32gb(model=name),
        lambda: ParseOptions(model=name),
        lambda: checked_options(model=name),
    ):
        with pytest.raises(ConfigurationError, match="this computer"):
            enter()


@pytest.mark.req("REQ-23")
@pytest.mark.parametrize("name", LOCAL)
def test_a_local_name_passes(name: str):
    assert not is_cloud_model(name)
    assert ReaderConfig(model=name).model == ParseOptions(model=name).model == name


@pytest.mark.req("REQ-23")
def test_a_toml_config_with_a_cloud_tag_is_refused(tmp_path: Path):
    file = tmp_path / "c.toml"
    file.write_text('model = "gpt-oss:cloud"\n')
    with pytest.raises(ConfigurationError):
        ReaderConfig.from_toml(file)


@pytest.mark.req("REQ-23")
@pytest.mark.parametrize("where", ["config", "options"])
def test_a_name_that_skipped_validation_is_refused_before_the_file_is_read(tmp_path: Path, where: str):
    cfg = ReaderConfig(out_dir=tmp_path / "out", recipes_dir=tmp_path / "r", record_runs=False)
    options = ParseOptions()
    if where == "config":
        cfg = cfg.model_copy(update={"model": "x:cloud"})
    else:
        options = options.model_copy(update={"model": "x:cloud"})
    ocr = FakeOCR([])
    with build_service(cfg, ocr=ocr, llm=object()) as service, pytest.raises(ConfigurationError):
        service.parse(ParseRequest(data=_png(), filename="a.png", options=options))
    assert not list(tmp_path.rglob("report.json"))


@pytest.mark.req("REQ-23")
def test_cli_parse_refuses_a_cloud_tag(tmp_path: Path):
    file = tmp_path / "a.csv"
    file.write_text("Date,Amount\n2026-01-01,1.00\n")
    result = CliRunner().invoke(cli_app, ["parse", str(file), "--model", "x:cloud", "--out", str(tmp_path / "out")])
    assert result.exit_code == EXIT
    assert "x:cloud" in result.output
    assert not (tmp_path / "out").exists()


@pytest.mark.req("REQ-23")
def test_doctor_refuses_a_cloud_tag(tmp_path: Path):
    file = tmp_path / "c.toml"
    file.write_text('model = "x:cloud"\n')
    result = CliRunner().invoke(cli_app, ["doctor", "-c", str(file)])
    assert result.exit_code == EXIT


# ------------------------------------------------------------------ what the server says


class Server:
    """A fake model server; ``chats`` holds each request that carried a document."""

    def __init__(self, show: Show, models: tuple[str, ...] = ("alias:latest",)) -> None:
        self.show, self.models = show, models
        self.chats: list[httpx.Request] = []
        self.shown: list[Any] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/show":
            self.shown.append(json.loads(request.content))
            return self.show()
        if path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": m} for m in self.models]})
        if path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": m} for m in self.models]})
        if path == "/api/version":
            return httpx.Response(200, json={"version": "1"})
        self.chats.append(request)
        message = {"content": '{"a": 1}'}
        return httpx.Response(200, json={"message": message, "choices": [{"message": message}]})

    def client(self, name: str = "ollama") -> Any:
        transport = httpx.MockTransport(self)
        if name == "openai":
            return OpenAICompatProvider(URL, timeout=1, temperature=0, max_tokens=9, transport=transport)
        return OllamaProvider(URL, timeout=1, temperature=0, num_ctx=8, max_tokens=9, keep_alive="1m", think=False,
                              transport=transport)  # fmt: skip


def says(body: Any, status: int = 200) -> Show:
    return lambda: httpx.Response(status, json=body)


def slow() -> httpx.Response:
    raise httpx.ReadTimeout("slow")


def read(client: Any, model: str = "alias") -> Any:
    return LocalVisionOCR(client).transcribe(PageImage(number=1, image_png=b"x"), model=model)


def ask(client: Any, model: str = "alias") -> Any:
    return LocalLanguageModel(client).complete_json(model=model, system="s", prompt="p", schema={})


PROVIDERS = pytest.mark.parametrize("provider", ["ollama", "openai"])
CALLS = pytest.mark.parametrize("call", [read, ask], ids=["vision", "text"])


@pytest.mark.req("REQ-23")
@PROVIDERS
@CALLS
@pytest.mark.parametrize("body", [REMOTE, {"remote_host": "x"}, {"remote_model": "x"}], ids=["both", "host", "model"])
def test_a_model_the_server_runs_elsewhere_gets_no_document(provider: str, call: Any, body: dict[str, str]):
    server = Server(says(body))
    with pytest.raises(ConfigurationError, match="alias"):
        call(server.client(provider))
    assert server.chats == []
    assert server.shown == [{"model": "alias"}]


@pytest.mark.req("REQ-23")
@PROVIDERS
@CALLS
def test_a_cloud_name_is_not_even_asked_about(provider: str, call: Any):
    server = Server(says({}))
    with pytest.raises(ConfigurationError):
        call(server.client(provider), "x:cloud")
    assert server.chats == server.shown == []


@pytest.mark.req("REQ-05")
@PROVIDERS
@CALLS
@pytest.mark.parametrize("show", [says({"details": {}}), says({"error": "no"}, 404)], ids=["local", "unknown"])
def test_a_local_model_is_called(provider: str, call: Any, show: Show):
    server = Server(show)
    call(server.client(provider))
    assert len(server.chats) == 1


@pytest.mark.req("REQ-23")
def test_the_server_is_asked_before_each_call():
    server = Server(says({}))
    client = server.client()
    read(client)
    server.show = says(REMOTE)
    with pytest.raises(ConfigurationError):
        read(client)
    assert len(server.chats) == 1


NO_ANSWER = {"error": says({}, 500), "list": says([]), "html": lambda: httpx.Response(200, text="<html>"), "slow": slow}


@pytest.mark.req("REQ-23")
@PROVIDERS
@CALLS
@pytest.mark.parametrize("show", NO_ANSWER.values(), ids=NO_ANSWER)
def test_a_server_that_does_not_say_gets_no_document(provider: str, call: Any, show: Show):
    server = Server(show)
    with pytest.raises(ModelCallFailed):
        call(server.client(provider))
    assert server.chats == []


@pytest.mark.req("REQ-23")
@pytest.mark.parametrize("show", [says({}, 404), says({}, 405), says({}, 501), says({"error": "Unexpected endpoint"})])
def test_another_server_need_not_know_the_question(show: Show):
    server = Server(show)
    ask(server.client("openai"))
    assert len(server.chats) == 1


@pytest.mark.req("REQ-23")
def test_a_refused_model_does_not_count_as_called():
    calls: list[ModelCall] = []
    with pytest.raises(ConfigurationError), timed("vision", "alias", calls.append):
        read(Server(says(REMOTE)).client())
    from application.model_calls import NOT_ASKED

    assert calls[0].outcome in NOT_ASKED


@pytest.fixture
def cli(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    def run(server: Server, *args: str) -> Any:
        monkeypatch.delenv("OLLAMA_HOST", raising=False)
        monkeypatch.setattr("adapters.models.make_client", lambda *_, **__: server.client())
        monkeypatch.setattr("security.check_model_server", lambda *_: "ollama")
        monkeypatch.setattr("adapters.models.local.check_model_server", lambda *_: "ollama")
        config = tmp_path / "c.toml"
        config.write_text(f'model = "alias"\nrecipes_dir = "{tmp_path / "recipes"}"\n')
        return CliRunner().invoke(cli_app, [*args, "-c", str(config)])

    return run


@pytest.mark.req("REQ-23")
def test_cli_parse_stops_on_a_model_that_runs_elsewhere(cli: Any, tmp_path: Path):
    file, server = tmp_path / "a.png", Server(says(REMOTE))
    file.write_bytes(_png())
    result = cli(server, "parse", str(file), "--out", str(tmp_path / "out"))
    assert result.exit_code == EXIT, result.output
    assert isinstance(result.exception, SystemExit)  # a message, not a traceback
    assert "alias" in result.output
    assert server.chats == []


@pytest.mark.req("REQ-23")
def test_doctor_fails_a_model_that_runs_elsewhere(cli: Any):
    result = cli(Server(says(REMOTE)), "doctor")
    assert result.exit_code == 1
    assert "alias runs on another server" in " ".join(result.output.split())


# ------------------------------------------------------------------ the dashboard's button


@pytest.fixture
def button(monkeypatch: pytest.MonkeyPatch):
    def press(show: Show, model: str = "alias") -> tuple[bool, str]:
        monkeypatch.setattr(check, "make_client", lambda *_, **__: Server(show).client())
        cfg = SimpleNamespace(
            base_url=None, provider="ollama", verify_model_server=False, model=model,
            allowed_model_hosts=("127.0.0.1",), allowed_model_servers=[],
        )  # fmt: skip
        return check.check_model(cfg)

    return press


@pytest.mark.req("REQ-23")
def test_the_button_names_a_model_that_runs_elsewhere(button: Any):
    ok, text = button(says(REMOTE))
    assert not ok
    assert "another server" in text
    assert "ollama.com" not in text
    assert not button(says({}), "x:cloud")[0]
    assert button(says({}))[0]


@pytest.mark.req("REQ-23")
def test_the_button_is_not_green_when_the_server_does_not_say(button: Any):
    assert not button(slow)[0]


@pytest.mark.req("REQ-23")
def test_remote_lookup_reports_the_error_of_a_dead_server():
    with pytest.raises(ProviderError):
        Server(slow).client("openai").runs_remotely("alias")
