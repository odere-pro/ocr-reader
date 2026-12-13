from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class JobScope:
    check: Callable[[], None]
    remaining: Callable[[], float | None]


_scope: ContextVar[JobScope | None] = ContextVar("job_scope", default=None)
_default_limit: ContextVar[float | None] = ContextVar("job_default_limit", default=None)


@contextmanager
def activate(scope: JobScope) -> Iterator[None]:
    token = _scope.set(scope)
    try:
        yield
    finally:
        _scope.reset(token)


@contextmanager
def default_limit(seconds: float) -> Iterator[None]:
    token = _default_limit.set(seconds)
    try:
        yield
    finally:
        _default_limit.reset(token)


def limit(timeout_s: float | None) -> float | None:
    return timeout_s or _default_limit.get()


def check() -> None:
    scope = _scope.get()
    if scope is not None:
        scope.check()


def remaining() -> float | None:
    scope = _scope.get()
    return scope.remaining() if scope is not None else None
