from __future__ import annotations

import threading

from ops.gateway.ports import Completion, ModelCall

EMPTY = Completion("")


class FakeModelClient:
    def __init__(
        self,
        reply: Completion = EMPTY,
        *,
        error: Exception | None = None,
        delay_s: float = 0.0,
        hold: threading.Event | None = None,
    ) -> None:
        self.reply, self.error, self.delay_s, self.hold = reply, error, delay_s, hold
        self.calls: list[ModelCall] = []
        self.most_at_once = 0
        self._active = 0
        self._lock = threading.Lock()

    def complete(self, call: ModelCall, timeout_s: float) -> Completion:
        with self._lock:
            self.calls.append(call)
            self._active += 1
            self.most_at_once = max(self.most_at_once, self._active)
        try:
            if self.hold is not None:
                self.hold.wait()
            elif self.delay_s:
                threading.Event().wait(self.delay_s)
            if self.error is not None:
                raise self.error
            return self.reply
        finally:
            with self._lock:
                self._active -= 1


class FakeClock:
    def __init__(self, now: float = 0.0) -> None:
        self.now = now
        self.reads = 0

    def monotonic(self) -> float:
        self.reads += 1
        return self.now
