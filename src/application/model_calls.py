"""One record per model call: who was asked, how many tokens, how long, how it ended. Names and numbers only, never
prompt or document text."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Literal

from domain.errors import classify

if TYPE_CHECKING:
    from typing import Any

    from application.pipeline import _Job

_log = logging.getLogger("ocr_reader")
# The model was not reached, not trusted, not local, or the job ended first: in the log, not in the count of calls.
NOT_ASKED = frozenset({"model_unavailable", "untrusted_server", "configuration", "cancelled", "timeout"})
Role = Literal["vision", "identify_bank", "draft_recipe"]


@dataclass(frozen=True)
class ModelCall:
    role: str
    model: str
    page: int | None
    tokens_in: int | None  # None: the server did not say
    tokens_out: int | None
    seconds: float  # wall time, the wait for a free model included
    outcome: str  # "ok" or an error code


OnCall = Callable[[ModelCall], object]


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
        outcome = ""  # the process is being stopped
        raise
    finally:
        if outcome:
            seconds = round(time.monotonic() - start, 3)
            call = ModelCall(role, usage.model, page, usage.tokens_in, usage.tokens_out, seconds, outcome)
            try:
                on_call(call)
            except Exception:  # a log that cannot be written must not change what the model answered
                _log.warning("model call not recorded", exc_info=True)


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
            self._emit(job, "model.call", **asdict(call))

        return count
