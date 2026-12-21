from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from typing import Any

from adapters.models.digest import DigestGuard
from adapters.models.http import Provider, ProviderError, ProviderTimeout
from adapters.models.prompts import get_profile
from application.model_calls.untrusted import find_pii
from application.ports import OCRResult, PageImage, RepairContext
from application.runs import job_scope
from domain.kernel.errors import ModelCallFailed, ModelUnavailable
from security import DEFAULT_ALLOWED_SERVERS, LOOKUP_TIMEOUT_S, check_model_server

_log = logging.getLogger("ocr_reader")

SERVER_CHECK_SECONDS = 15.0
GATE_POLL_S = 0.5


class _ModelGate:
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
NO_GATE: AbstractContextManager[None] = nullcontext()


def configure_model_gate(limit: int) -> None:
    _gate.set_limit(limit)


class ServerGuard:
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


class PiiRefusedError(ModelCallFailed):
    def __init__(self, kinds: list[str]) -> None:
        super().__init__(f"model call refused: the prompt holds an unmasked {', '.join(kinds)}")
        self.kinds = kinds


def refuse_pii(*texts: str) -> None:
    if kinds := sorted({kind for text in texts for kind in find_pii(text)}):
        raise PiiRefusedError(kinds)


@contextmanager
def _model_call(gate: AbstractContextManager[None] | None) -> Iterator[None]:
    try:
        with _gate if gate is None else gate:
            job_scope.check()
            yield
    except ProviderError as exc:
        job_scope.check()
        if _unavailable(exc):
            raise ModelUnavailable(str(exc)) from exc
        raise ModelCallFailed(str(exc)) from exc


class LocalVisionOCR:
    def __init__(
        self,
        provider: Provider,
        *,
        profile: str | None = None,
        guard: ServerGuard | None = None,
        digest: DigestGuard | None = None,
        gate: AbstractContextManager[None] | None = None,
    ) -> None:
        self.provider, self.profile = provider, profile
        self.guard, self.digest, self.gate = guard, digest, gate

    def transcribe(self, page: PageImage, *, model: str, repair_context: RepairContext | None = None) -> OCRResult:
        if self.guard:
            self.guard.check()
        chosen = get_profile(model, self.profile)
        system, prompt = chosen.messages(page.text_layer or None, capture=page.capture, repair=repair_context)
        prompt_hash = chosen.prompt_hash(page.text_layer or None, capture=page.capture, repair=repair_context)
        start = time.monotonic()
        with _model_call(self.gate):
            if self.digest:
                self.digest.check(model)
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
    def __init__(
        self,
        provider: Any,
        *,
        guard: ServerGuard | None = None,
        digest: DigestGuard | None = None,
        gate: AbstractContextManager[None] | None = None,
    ) -> None:
        self.provider = provider
        self.guard, self.digest, self.gate = guard, digest, gate
        self._local = threading.local()

    @property
    def last_usage(self) -> tuple[int, int]:
        return getattr(self._local, "usage", (0, 0))

    def complete_json(self, *, model: str, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        self._local.usage = (0, 0)
        refuse_pii(system, prompt)
        if self.guard:
            self.guard.check()
        with _model_call(self.gate):
            if self.digest:
                self.digest.check(model)
            self.provider.last_usage = (0, 0)
            try:
                return self.provider.complete_json(model=model, system=system, prompt=prompt, schema=schema)
            finally:
                self._local.usage = tuple(self.provider.last_usage)
