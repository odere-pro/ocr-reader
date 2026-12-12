"""The running job's deadline and cancel, for outbound adapters whose ports carry neither.

``ParseStatementService.parse`` activates a scope around its stages. A ``ContextVar`` does not follow into a new
thread: code that calls a model from its own thread must copy the context there.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class JobScope:
    check: Callable[[], None]
    """Raises JobTimeout or JobCancelled."""
    remaining: Callable[[], float | None]
    """Seconds to the deadline. None without a deadline."""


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
    """Jobs started here without a ``timeout_s`` get this one. It is the caller's, not an option: no job id changes."""
    token = _default_limit.set(seconds)
    try:
        yield
    finally:
        _default_limit.reset(token)


def limit(timeout_s: float | None) -> float | None:
    """A job's time limit in seconds: its own ``timeout_s``, else the caller's default, else none."""
    return timeout_s or _default_limit.get()


def check() -> None:
    """Raise the active job's ``JobTimeout`` or ``JobCancelled``; outside a job, do nothing."""
    scope = _scope.get()
    if scope is not None:
        scope.check()


def remaining() -> float | None:
    scope = _scope.get()
    return scope.remaining() if scope is not None else None
