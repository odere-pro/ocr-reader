from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest

from adapters.models import OllamaProvider, http, local
from adapters.models.http import ProviderError, ProviderTimeout, VisionResult
from application.ports import CancelToken, OCRResult, PageImage, ParseRequest
from application.ports.fakes import FixedClock
from application.runs import job_scope
from application.runs.job_scope import JobScope
from domain.kernel.errors import ConfigurationError, JobCancelled, JobTimeout, ModelCallFailed
from tests.test_use_case import GOOD_MD, RAGGED_MD, WRONG_MD, FakeOCR, req, scan_pdf, service

URL = "http://127.0.0.1:11434"
PAGE = PageImage(number=1, image_png=b"x")
WAIT_S = 10.0


@dataclass
class JobClock:
    t: float = 0.0

    def __call__(self) -> float:
        return self.t


@dataclass
class Job:
    deadline: float | None = None
    clock: JobClock = field(default_factory=JobClock)
    token: CancelToken = field(default_factory=CancelToken)

    def scope(self) -> JobScope:
        return JobScope(check=self._check, remaining=self._remaining)

    def _check(self) -> None:
        if self.token.cancelled:
            raise JobCancelled("cancelled by caller")
        if self.deadline is not None and self.clock() > self.deadline:
            raise JobTimeout("job exceeded its limit")

    def _remaining(self) -> float | None:
        return None if self.deadline is None else self.deadline - self.clock()


@dataclass
class Vision:
    act: Callable[[int], str] = lambda n: GOOD_MD
    calls: int = 0
    name: str = "fake"
    base_url: str = URL

    def vision(self, **_: Any) -> VisionResult:
        self.calls += 1
        return VisionResult(text=self.act(self.calls))

    def complete_json(self, **_: Any) -> dict[str, Any]:
        self.calls += 1
        self.act(self.calls)
        return {}

    def list_models(self) -> list[str]:
        return []

    def runs_remotely(self, model: str) -> bool:
        return False

    def close(self) -> None:
        pass


@pytest.fixture(autouse=True)
def one_call_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(local, "_gate", local._ModelGate(1))


@pytest.fixture
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    out: list[float] = []
    monkeypatch.setattr(http.time, "sleep", out.append)
    return out


def ollama(handler: Callable[[httpx.Request], httpx.Response], timeout: float = 120) -> OllamaProvider:
    return OllamaProvider(URL, timeout=timeout, temperature=0, num_ctx=8192, max_tokens=4096, keep_alive="5m",
                          think=False, transport=httpx.MockTransport(handler))  # fmt: skip


@pytest.fixture
def busy_gate() -> Iterator[Callable[[], None]]:
    held, release = threading.Event(), threading.Event()

    def hold() -> None:
        with local._gate:
            held.set()
            release.wait(WAIT_S)

    holder = threading.Thread(target=hold)
    holder.start()
    assert held.wait(WAIT_S)
    yield release.set
    release.set()
    holder.join(WAIT_S)


def run_call(job: Job | None, provider: Vision, out: list[Any]) -> threading.Thread:
    def call() -> None:
        ocr = local.LocalVisionOCR(provider)
        try:
            if job is None:
                out.append(ocr.transcribe(PAGE, model="m"))
            else:
                with job_scope.activate(job.scope()):
                    out.append(ocr.transcribe(PAGE, model="m"))
        except Exception as exc:
            out.append(exc)

    thread = threading.Thread(target=call)
    thread.start()
    return thread


@pytest.mark.req("REQ-22")
def test_a_job_cancelled_while_it_queues_leaves_the_gate_without_a_call(busy_gate):
    job, provider, out = Job(), Vision(), []
    waiter = run_call(job, provider, out)
    waiter.join(0.1)
    assert waiter.is_alive()
    job.token.cancel()
    waiter.join(WAIT_S)
    assert [type(e) for e in out] == [JobCancelled]
    assert provider.calls == 0


@pytest.mark.req("REQ-22")
def test_a_job_past_its_deadline_while_it_queues_times_out(busy_gate):
    job, provider, out = Job(deadline=5), Vision(), []
    waiter = run_call(job, provider, out)
    job.clock.t = 6
    waiter.join(WAIT_S)
    assert [type(e) for e in out] == [JobTimeout]
    assert provider.calls == 0


@pytest.mark.req("REQ-22")
def test_a_cancelled_waiter_takes_no_slot_and_no_wakeup_from_the_next_one(busy_gate):
    job, other, out, result = Job(), Vision(), [], []
    cancelled = run_call(job, Vision(), out)
    waiting = run_call(None, other, result)
    waiting.join(0.1)
    job.token.cancel()
    busy_gate()
    cancelled.join(WAIT_S)
    waiting.join(WAIT_S)
    assert [type(e) for e in out] == [JobCancelled]
    assert isinstance(result[0], OCRResult)
    assert local._gate._active == 0


@pytest.mark.req("REQ-22")
def test_a_cancelled_job_does_not_start_a_call_on_a_free_gate():
    job, provider = Job(), Vision()
    job.token.cancel()
    with job_scope.activate(job.scope()):
        with pytest.raises(JobCancelled):
            local.LocalVisionOCR(provider).transcribe(PAGE, model="m")
        with pytest.raises(JobCancelled):
            local.LocalLanguageModel(provider).complete_json(model="m", system="s", prompt="p", schema={})
    assert provider.calls == 0
    assert local._gate._active == 0


@pytest.mark.req("REQ-22")
def test_the_read_timeout_is_clamped_to_the_time_left(sleeps):
    seen: list[dict[str, float]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.extensions["timeout"])
        return httpx.Response(200, json={"models": []})

    job = Job(deadline=30)
    with job_scope.activate(job.scope()):
        ollama(handler).list_models()
        ollama(handler, timeout=7).list_models()
        job.clock.t = 30.0
        ollama(handler).list_models()
    with job_scope.activate(Job().scope()):
        ollama(handler).list_models()
    ollama(handler).list_models()
    assert [t["read"] for t in seen] == [30, 7, 0.1, 120, 120]
    assert {t["connect"] for t in seen} == {http.CONNECT_TIMEOUT_S}


@pytest.mark.req("REQ-22")
def test_no_retry_and_no_backoff_for_a_job_cancelled_during_a_send(sleeps):
    job, sent = Job(), []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(1)
        job.token.cancel()
        return httpx.Response(503)

    with job_scope.activate(job.scope()), pytest.raises(JobCancelled):
        ollama(handler).list_models()
    assert (len(sent), sleeps) == (1, [])


@pytest.mark.req("REQ-22")
def test_no_resend_when_the_deadline_passes_during_the_backoff(monkeypatch):
    job, sent = Job(deadline=1), []
    monkeypatch.setattr(http.time, "sleep", lambda s: setattr(job.clock, "t", job.clock.t + 2))

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(1)
        raise httpx.ConnectError("refused")

    with job_scope.activate(job.scope()), pytest.raises(JobTimeout):
        ollama(handler).list_models()
    assert len(sent) == 1


@pytest.mark.req("REQ-22")
def test_the_retry_without_think_is_not_sent_for_a_cancelled_job(sleeps):
    job, sent = Job(), []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/show":
            return httpx.Response(200, json={})
        sent.append(1)
        job.token.cancel()
        return httpx.Response(400, text="model does not support thinking")

    with job_scope.activate(job.scope()), pytest.raises(JobCancelled):
        ollama(handler).complete_json(model="m", system="s", prompt="p", schema={})
    assert len(sent) == 1


@pytest.mark.req("REQ-22")
@pytest.mark.parametrize("error", [ProviderTimeout("timed out"), ProviderError("unreachable"), ProviderError("500")])
def test_a_failed_call_of_an_expired_job_is_the_jobs_timeout(error):
    job = Job(deadline=5)

    def late(n: int) -> str:
        job.clock.t = 6
        raise error

    for call in (
        lambda: local.LocalVisionOCR(Vision(late)).transcribe(PAGE, model="m"),
        lambda: local.LocalLanguageModel(Vision(late)).complete_json(model="m", system="s", prompt="p", schema={}),
    ):
        job.clock.t = 0
        with job_scope.activate(job.scope()), pytest.raises(JobTimeout):
            call()


@pytest.mark.req("REQ-22")
def test_a_failed_call_of_a_live_job_still_fails_only_the_page():
    def slow(n: int) -> str:
        raise ProviderTimeout("timed out")

    with job_scope.activate(Job(deadline=5).scope()), pytest.raises(ModelCallFailed):
        local.LocalVisionOCR(Vision(slow)).transcribe(PAGE, model="m")


def parse_with(act: Callable[[int], str], clock: FixedClock, token: CancelToken | None = None, llm: Any = None) -> Any:
    provider = Vision(act)
    svc, _, _ = service(local.LocalVisionOCR(provider), llm, clock=clock)
    return svc.parse(req("scan.pdf", scan_pdf(), timeout_s=60), cancel=token), provider


@pytest.mark.req("REQ-22")
@pytest.mark.parametrize(
    ("markdown", "last"), [(GOOD_MD, 1), (GOOD_MD, 2), (RAGGED_MD, 2), (RAGGED_MD, 3), (WRONG_MD, 3)]
)
def test_the_clamped_timeout_ends_the_job_as_timeout_not_as_a_failed_page(markdown, last):
    clock = FixedClock()

    def act(n: int) -> str:
        if n < last:
            return markdown
        clock.advance(61)
        raise ProviderTimeout("timed out")

    result, provider = parse_with(act, clock)
    assert (result.metadata.status, result.metadata.error_code) == ("failed", "timeout")
    assert provider.calls == last


@pytest.mark.req("REQ-22")
@pytest.mark.parametrize("last", [1, 2])
def test_a_job_cancelled_during_a_call_that_then_fails_ends_as_cancelled(last):
    token = CancelToken()

    def act(n: int) -> str:
        if n < last:
            return GOOD_MD
        token.cancel()
        raise ProviderError("simulated failure")

    result, provider = parse_with(act, FixedClock(), token)
    assert (result.metadata.status, result.metadata.error_code) == ("failed", "cancelled")
    assert provider.calls == last


_UNKNOWN = (
    "# Fiktivbanken AB\n\n| Dag | Vad | Kronor | Kvar |\n|---|---|---:|---:|\n"
    "| 2026-09-28 | RÄNTA | -21 304,16 | 95 695,84 |\n| 2026-09-29 | TESTA | -109,00 | 95 586,84 |\n"
)


@pytest.mark.req("REQ-22")
@pytest.mark.parametrize("call", [1, 2])
def test_the_text_model_tasks_do_not_swallow_the_jobs_timeout(call):
    clock = FixedClock()

    def late(n: int) -> str:
        if n == call:
            clock.advance(61)
        raise ProviderTimeout("timed out")

    text = Vision(late)
    result, _ = parse_with(lambda n: _UNKNOWN, clock, llm=local.LocalLanguageModel(text))
    assert (result.metadata.error_code, text.calls) == ("timeout", call)


@pytest.mark.req("REQ-22")
def test_a_parse_queued_behind_another_job_stops_on_cancel(busy_gate):
    token, provider, out = CancelToken(), Vision(), []
    svc, _, _ = service(local.LocalVisionOCR(provider))
    worker = threading.Thread(target=lambda: out.append(svc.parse(req("scan.pdf", scan_pdf()), cancel=token)))
    worker.start()
    time.sleep(0.2)  # lint-tests: ok the model gate shows no waiting count, so no event can say the job queued
    token.cancel()
    worker.join(WAIT_S)
    assert out[0].metadata.error_code == "cancelled"
    assert provider.calls == 0


@pytest.mark.req("REQ-22")
def test_parse_sets_the_scope_for_its_stages_and_clears_it():
    seen: list[float | None] = []

    @dataclass
    class Probe(FakeOCR):
        def transcribe(self, page: PageImage, *, model: str, repair_context: Any = None) -> OCRResult:
            seen.append(job_scope.remaining())
            return super().transcribe(page, model=model)

    clock = FixedClock()
    clock.advance(100)
    svc, _, _ = service(Probe([GOOD_MD]), clock=clock)
    svc.parse(req("scan.pdf", scan_pdf(), timeout_s=60))
    svc.parse(req("scan.pdf", scan_pdf()))
    assert (seen[0], seen[-1]) == (60, None)
    assert job_scope.remaining() is None


@pytest.mark.req("REQ-22")
def test_the_scope_is_cleared_when_parse_raises():
    svc, _, _ = service(None)
    with pytest.raises(ConfigurationError):
        svc.parse(req("scan.pdf", scan_pdf(), timeout_s=60))
    with pytest.raises(ConfigurationError):
        svc.parse(ParseRequest())
    assert job_scope.remaining() is None


@pytest.mark.req("REQ-22")
def test_a_nested_scope_restores_the_outer_one():
    with job_scope.activate(Job(deadline=10).scope()):
        with job_scope.activate(Job(deadline=3).scope()):
            assert job_scope.remaining() == 3
        assert job_scope.remaining() == 10
    assert job_scope.remaining() is None
    job_scope.check()
