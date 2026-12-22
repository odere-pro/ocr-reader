from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from application.ports import Clock
from domain.kernel.audit import AuditEvent, ModelRole
from domain.kernel.errors import Code, classify

if TYPE_CHECKING:
    from application.pipeline import _Job

_log = logging.getLogger("ocr_reader")
NOT_ASKED = frozenset(
    {
        Code.MODEL_UNAVAILABLE,
        Code.MODEL_NOT_EVALUATED,
        Code.UNTRUSTED_SERVER,
        Code.CONFIGURATION,
        Code.CANCELLED,
        Code.TIMEOUT,
    }
)
Role = ModelRole


ModelCall = AuditEvent
OnCall = Callable[[ModelCall], object]


class AuditWriter:
    def __init__(self, on_call: OnCall) -> None:
        self._on_call = on_call

    def write(self, **fields: Any) -> None:
        try:
            self._on_call(AuditEvent.model_validate(fields))
        except Exception:
            _log.warning("model call not recorded", exc_info=True)


class Usage:
    def __init__(self, model: str) -> None:
        self.model = model
        self.tokens_in: int | None = None
        self.tokens_out: int | None = None

    def tokens(self, tokens_in: int | None, tokens_out: int | None) -> None:
        self.tokens_in, self.tokens_out = tokens_in or None, tokens_out or None


@contextmanager
def timed(role: Role, model: str, on_call: OnCall, page: int | None = None, *, clock: Clock) -> Iterator[Usage]:
    usage, start, outcome = Usage(model), clock.monotonic(), "ok"
    try:
        yield usage
    except Exception as exc:
        outcome = classify(exc).code
        raise
    except BaseException:
        outcome = ""
        raise
    finally:
        if outcome:
            seconds = round(clock.monotonic() - start, 3)
            AuditWriter(on_call).write(
                role=role,
                model=usage.model,
                page=page,
                tokens_in=usage.tokens_in,
                tokens_out=usage.tokens_out,
                seconds=seconds,
                outcome=outcome,
            )


class ModelCallCounter:
    if TYPE_CHECKING:

        def _emit(self, job: _Job, event: str, **fields: Any) -> None: ...

    def _called(self, job: _Job) -> OnCall:
        def count(call: ModelCall) -> None:
            models = job.meta.models
            if call.outcome not in NOT_ASKED:
                models.calls += 1
                if call.model not in models.used:
                    models.used.append(call.model)
            models.tokens_in += call.tokens_in or 0
            models.tokens_out += call.tokens_out or 0
            if call.outcome != Code.MODEL_NOT_EVALUATED:
                models.seconds = round(models.seconds + call.seconds, 3)
            self._emit(job, "model.call", **call.model_dump())

        return count
