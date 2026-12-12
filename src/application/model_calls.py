"""One record per model call: who was asked, how many tokens, how long, how it ended. Names and numbers only, never
prompt or document text."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from domain.audit import AuditEvent, ModelRole
from domain.errors import classify

if TYPE_CHECKING:
    from application.pipeline import _Job

_log = logging.getLogger("ocr_reader")
NOT_ASKED = frozenset({"model_unavailable", "untrusted_server", "configuration", "cancelled", "timeout"})
"""The model was not reached, not trusted, not local, or the job ended first. The log holds these calls. The call count
does not."""
Role = ModelRole


ModelCall = AuditEvent
"""The record of one model call. ``AuditWriter`` hands it to the job."""
OnCall = Callable[[ModelCall], object]


class AuditWriter:
    """Hands each audit record to the job. A failure to record never fails the model call.

    A field that the record refuses, such as a model name with a space, gives a warning in the log and no record.
    """

    def __init__(self, on_call: OnCall) -> None:
        self._on_call = on_call

    def write(self, **fields: Any) -> None:
        try:
            self._on_call(AuditEvent.model_validate(fields))
        except Exception:
            _log.warning("model call not recorded", exc_info=True)


class Usage:
    """What the caller learns during the call."""

    def __init__(self, model: str) -> None:
        self.model = model
        self.tokens_in: int | None = None
        self.tokens_out: int | None = None

    def tokens(self, tokens_in: int | None, tokens_out: int | None) -> None:
        self.tokens_in, self.tokens_out = tokens_in or None, tokens_out or None


@contextmanager
def timed(role: Role, model: str, on_call: OnCall, page: int | None = None) -> Iterator[Usage]:
    """Report the call made in this block, also when it fails."""
    usage, start, outcome = Usage(model), time.monotonic(), "ok"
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
            seconds = round(time.monotonic() - start, 3)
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
    """Mixin for ``ParseStatementService``: every call goes to the job's totals and to the log."""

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
            models.seconds = round(models.seconds + call.seconds, 3)
            self._emit(job, "model.call", **call.model_dump())

        return count
