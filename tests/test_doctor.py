from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from typer.testing import CliRunner

from adapters.cli.app import app as cli_app
from adapters.models.ollama import OllamaProvider
from application.ports.settings import DEFAULT_MODEL

URL = "http://127.0.0.1:11434"
DIGEST = "d1"
Show = httpx.Response | Exception


def _provider(show: Show, models: list[str], seen: list[httpx.Request]) -> OllamaProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": m, "digest": DIGEST} for m in models]})
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.40.18"})
        if isinstance(show, Exception):
            raise show
        return show

    return OllamaProvider(URL, timeout=1.0, temperature=0.0, num_ctx=1024, max_tokens=16, keep_alive="1m", think=False,
                          transport=httpx.MockTransport(handler))  # fmt: skip


def _details(fmt: Any, level: Any) -> httpx.Response:
    return httpx.Response(200, json={"details": {"format": fmt, "quantization_level": level}})


@pytest.fixture
def doctor(monkeypatch, tmp_path):
    def run(
        show: Show,
        *,
        model: str = DEFAULT_MODEL,
        installed: list[str] | None = None,
        text: str = "",
        digest: str = DIGEST,
    ):
        seen: list[httpx.Request] = []
        provider = _provider(show, [model] if installed is None else installed, seen)
        monkeypatch.delenv("OLLAMA_HOST", raising=False)
        monkeypatch.setattr("adapters.models.make_client", lambda *_, **__: provider)
        monkeypatch.setattr("security.check_model_server", lambda *_: "ollama")
        config = tmp_path / "config.toml"
        record = f'\n[model_digests]\n"{model}" = "{digest}"\n' if digest else ""
        config.write_text(f'model = "{model}"\nrecipes_dir = "{tmp_path / "recipes"}"\n{text}{record}')
        result = CliRunner().invoke(cli_app, ["doctor", "-c", str(config)])
        return result.exit_code, " ".join(result.output.split()), seen

    return run


@pytest.mark.req("REQ-16")
def test_the_measured_build_passes(doctor):
    code, out, seen = doctor(_details("gguf", "Q4_K_M"))
    assert code == 0, out
    assert "✓ build of qwen3.5:latest: gguf Q4_K_M" in out
    show = next(r for r in seen if r.url.path == "/api/show")
    assert json.loads(show.content) == {"model": DEFAULT_MODEL}
    assert {r.url.host for r in seen} == {"127.0.0.1"}


@pytest.mark.req("REQ-16")
@pytest.mark.parametrize(
    ("fmt", "level"),
    [("safetensors", "nvfp4"), ("safetensors", ""), ("", "NVFP4"), ("mlx", None), ("gguf", "mlx-4bit")],
)
@pytest.mark.parametrize("model", [DEFAULT_MODEL, "qwen3.5:9b-custom"])
def test_the_rejected_build_without_an_eval_record_is_a_warning(doctor, fmt, level, model):
    code, out, _ = doctor(_details(fmt, level), model=model, digest="other")
    assert code == 1, out
    assert f"! build of {model}" in out
    assert "docs/models.md" in out


@pytest.mark.req("REQ-16")
def test_the_default_model_in_another_quantization_without_an_eval_record_is_a_warning(doctor):
    code, out, _ = doctor(_details("gguf", "Q8_0"), digest="other")
    assert code == 1
    assert "! build of qwen3.5:latest: gguf Q8_0" in out


@pytest.mark.req("REQ-16")
@pytest.mark.parametrize(("fmt", "level"), [("safetensors", "nvfp4"), ("gguf", "Q8_0"), ("gguf", "Q4_K_M")])
def test_the_build_with_an_eval_record_passes_whatever_its_format(doctor, fmt, level):
    code, out, _ = doctor(_details(fmt, level))
    assert code == 0, out
    assert f"✓ build of qwen3.5:latest: {fmt} {level}, the evaluated build" in out
    assert "! build of" not in out


@pytest.mark.req("REQ-16")
def test_a_model_picked_on_purpose_in_another_quantization_passes(doctor):
    code, out, _ = doctor(_details("gguf", "Q8_0"), model="other:12b")
    assert code == 0
    assert "✓ build of other:12b: gguf Q8_0" in out


@pytest.mark.req("REQ-16")
@pytest.mark.parametrize(
    "show",
    [
        httpx.Response(200, json={}),
        httpx.Response(200, json={"details": None}),
        httpx.Response(200, json={"details": {"format": 3, "quantization_level": ["Q4_K_M"]}}),
        httpx.Response(200, json={"details": {"format": "gguf"}}),
        httpx.Response(404, text="not found"),
    ],
    ids=["empty", "no details", "odd types", "no quantization", "old ollama"],
)
def test_a_build_that_cannot_be_read_is_unknown_not_a_failure(doctor, show):
    code, out, _ = doctor(show)
    assert code == 0, out
    assert "build of qwen3.5:latest: unknown" in out


@pytest.mark.req("REQ-16")
@pytest.mark.parametrize(
    "show",
    [httpx.Response(200, json=[]), httpx.Response(200, text="<html>"), httpx.ReadTimeout("slow")],
    ids=["a list", "not json", "timeout"],
)
def test_a_server_that_does_not_say_where_the_model_runs_fails(doctor, show):
    code, out, _ = doctor(show)
    assert code == 1
    assert "/api/show" in out or "timed out" in out


@pytest.mark.req("REQ-16")
def test_server_text_is_printed_as_text_and_cut(doctor):
    _, out, _ = doctor(_details("[red]gguf[/nope]", "Q4\x1b[2J" + "x" * 500))
    assert "[red]gguf" in out
    assert "\x1b" not in out
    assert "x" * 100 not in out


@pytest.mark.req("REQ-16")
def test_a_missing_model_still_fails_and_its_build_is_not_asked(doctor):
    code, out, seen = doctor(_details("gguf", "Q4_K_M"), installed=["other:1b"])
    assert code == 1
    assert "missing" in out
    assert not [r for r in seen if r.url.path == "/api/show"]


@pytest.mark.req("REQ-16")
def test_the_evaluated_build_passes_the_eval_record_line(doctor):
    code, out, _ = doctor(_details("gguf", "Q4_K_M"))
    assert code == 0, out
    assert "✓ eval record: the installed build of qwen3.5:latest is the evaluated one" in out


@pytest.mark.req("REQ-16")
@pytest.mark.parametrize("digest", ["other", ""])
def test_a_build_without_an_eval_record_fails_doctor_as_parse_would(doctor, digest):
    code, out, _ = doctor(_details("gguf", "Q4_K_M"), digest=digest)
    assert code == 1, out
    assert "✗ eval record: the installed build of qwen3.5:latest has none, so parse refuses scans and photos" in out
