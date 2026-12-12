"""``VisionOCR`` and ``LanguageModel`` adapters over local model servers (Ollama / OpenAI-compatible).

``GATE_POLL_S`` is how often a queued call looks at its job's deadline and cancel. The check raises before a
slot is taken, so no slot needs to go back. One GPU serves the process: model calls run at most N at a time
(set with ``configure_model_gate``). The gate exists once. Reconfiguring changes its limit and never swaps the
object. Concurrent calls share one lookup. Behind a stuck lookup, a call does its own, so the check is never
skipped. DeepSeek-OCR grounding markup looks like ``<|ref|>label<|/ref|><|det|>[[x1, y1, x2, y2]]<|/det|>``. A
slow answer fails the page, not the job. A call cut short by the job's deadline ends the job. It is not a bad
page. A call without an answer must not report the usage of the one before it. The usage is read while the
call holds the gate.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from adapters.models.http import Provider, ProviderError, ProviderTimeout
from adapters.models.prompts import get_profile
from application import job_scope
from application.ports import OCRResult, PageImage, RepairContext
from domain.errors import ModelCallFailed, ModelUnavailable
from security import DEFAULT_ALLOWED_SERVERS, LOOKUP_TIMEOUT_S, check_model_server

_log = logging.getLogger("ocr_reader")

SERVER_CHECK_SECONDS = 15.0
GATE_POLL_S = 0.5


class _ModelGate:
    """Counting gate whose limit can change in place, so every holder and waiter shares one gate."""

    def __init__(self, limit: int) -> None:
        self.limit = max(1, limit)
        self._active = 0
        self._cond = threading.Condition()

    def set_limit(self, limit: int) -> None:
        with self._cond:
            self.limit = max(1, limit)
            self._cond.notify_all()

    def __enter__(self) -> None:
        with self._cond:
            while self._active >= self.limit:
                job_scope.check()
                self._cond.wait(GATE_POLL_S)
            self._active += 1

    def __exit__(self, *exc: object) -> None:
        with self._cond:
            self._active -= 1
            self._cond.notify()


_gate = _ModelGate(1)


def configure_model_gate(limit: int) -> None:
    _gate.set_limit(limit)


class ServerGuard:
    """Re-checks who owns the model port at most every few seconds; raises UntrustedServer if it isn't local."""

    def __init__(self, url: str, allowed: tuple[str, ...] = DEFAULT_ALLOWED_SERVERS, enabled: bool = True) -> None:
        self.url, self.allowed, self.enabled = url, allowed, enabled
        self.owner: str | None = None
        self._checked = -1e9
        self._lock = threading.Lock()
        self._warned = False

    def _fresh(self) -> bool:
        return time.monotonic() - self._checked < SERVER_CHECK_SECONDS

    def check(self) -> None:
        if not self.enabled or self._fresh():
            return
        locked = self._lock.acquire(timeout=LOOKUP_TIMEOUT_S)
        try:
            if not self._fresh():
                self._look_up()
        finally:
            if locked:
                self._lock.release()

    def _look_up(self) -> None:
        self.owner = check_model_server(self.url, self.allowed)
        self._checked = time.monotonic()
        if self.owner is None and not self._warned:
            self._warned = True
            _log.warning(
                "model server not verified: no owner found for the model port (no lsof, lsof timeout, or no listener "
                "visible to this user); model calls go on unchecked"
            )


_THINK_RE = re.compile(r"<think>.*?</think>", re.S | re.I)
_FENCE_RE = re.compile(r"^```[a-zA-Z]*[ \t]*\n(.*?)\n?```\s*$", re.S)
_GROUNDING_RE = re.compile(r"<\|ref\|>.*?<\|/ref\|>|<\|det\|>.*?<\|/det\|>", re.S)


def clean_markdown(raw: str) -> str:
    """Drop reasoning blocks, grounding markup and a wrapping ```markdown fence some models add."""
    text = _GROUNDING_RE.sub("", _THINK_RE.sub("", raw)).strip()
    match = _FENCE_RE.match(text)
    if match:
        text = match.group(1).strip()
    return text + "\n" if text else ""


def _unavailable(exc: ProviderError) -> bool:
    if isinstance(exc, ProviderTimeout):
        return False
    msg = str(exc).lower()
    return "unreachable" in msg or "not found" in msg or "404" in msg


@contextmanager
def _model_call() -> Iterator[None]:
    """One gated model call with typed errors. A job past its deadline or cancelled never starts one."""
    try:
        with _gate:
            job_scope.check()
            yield
    except ProviderError as exc:
        job_scope.check()
        if _unavailable(exc):
            raise ModelUnavailable(str(exc)) from exc
        raise ModelCallFailed(str(exc)) from exc


class LocalVisionOCR:
    def __init__(self, provider: Provider, *, profile: str | None = None, guard: ServerGuard | None = None) -> None:
        self.provider, self.profile = provider, profile
        self.guard = guard

    def transcribe(self, page: PageImage, *, model: str, repair_context: RepairContext | None = None) -> OCRResult:
        """A repair re-read (``repair_context``) gets the balance-repair prompt and never the text layer."""
        if self.guard:
            self.guard.check()
        chosen = get_profile(model, self.profile)
        system, prompt = chosen.messages(page.text_layer or None, capture=page.capture, repair=repair_context)
        prompt_hash = chosen.prompt_hash(page.text_layer or None, capture=page.capture, repair=repair_context)
        start = time.monotonic()
        with _model_call():
            result = self.provider.vision(model=model, prompt=prompt, image_png=page.image_png, system=system)
        return OCRResult(
            markdown=clean_markdown(result.text),
            model=model,
            seconds=round(time.monotonic() - start, 2),
            truncated=result.truncated,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            prompt_hash=prompt_hash,
        )


class LocalLanguageModel:
    def __init__(self, provider: Any, *, guard: ServerGuard | None = None) -> None:
        self.provider = provider
        self.guard = guard
        self._local = threading.local()

    @property
    def last_usage(self) -> tuple[int, int]:
        """(prompt, completion) tokens of this thread's latest call; the provider object is shared across jobs."""
        return getattr(self._local, "usage", (0, 0))

    def complete_json(self, *, model: str, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        self._local.usage = (0, 0)
        if self.guard:
            self.guard.check()
        with _model_call():
            self.provider.last_usage = (0, 0)
            try:
                return self.provider.complete_json(model=model, system=system, prompt=prompt, schema=schema)
            finally:
                self._local.usage = tuple(self.provider.last_usage)
