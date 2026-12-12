"""The things the dashboard does on a click, and the guards in front of them.

A page that refreshes by itself shows a result for ``RECENT_S`` seconds. One page's clicks run in turn, and a
cancel never waits for a slow model check. The user sees an error without its text, because the text can name
paths.
"""

from __future__ import annotations

import hmac
import logging
import secrets
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import parse_qs

from adapters.dashboard.context import DashboardContext
from adapters.dashboard.markup import esc

FORM = "application/x-www-form-urlencoded"
RECENT_S = 20.0
Form = Mapping[str, list[str]]
Act = Callable[[Form], tuple[bool, str]]
_log = logging.getLogger("ocr_reader.dashboard")


@dataclass(frozen=True)
class Result:
    """How the last click of a page ended."""

    ok: bool
    text: str
    at: str
    made: float = field(default_factory=time.monotonic)

    @property
    def recent(self) -> bool:
        return time.monotonic() - self.made < RECENT_S


def button(path: str, text: str, csrf: str, **fields: str) -> str:
    hidden = "".join(f'<input type="hidden" name="{esc(k)}" value="{esc(v)}">' for k, v in fields.items())
    return (
        f'<form method="post" action="{esc(path)}"><input type="hidden" name="csrf" value="{esc(csrf)}">{hidden}'
        f"<button>{esc(text)}</button></form>"
    )


def same_page(headers: Mapping[str, str]) -> bool:
    """Only a page of this very server may act: a form always sends ``Origin``, and it names host and port."""
    origin, site = headers.get("Origin"), headers.get("Sec-Fetch-Site")
    return origin == f"http://{headers.get('Host')}" and site in (None, "same-origin")


class Actions:
    def __init__(self, context: DashboardContext, cancel: Callable[[str], bool]) -> None:
        self.context, self.cancel = context, cancel
        self.csrf = secrets.token_hex(32)
        self.last: dict[str, Result] = {}
        self._locks: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)

    def has(self, path: str) -> bool:
        return path in self._all()

    def allowed(self, headers: Mapping[str, str], body: bytes) -> bool:
        sent = parse_qs(body.decode("utf-8", "replace")).get("csrf", [""])[0]
        if same_page(headers) and hmac.compare_digest(sent.encode(), self.csrf.encode()):
            return True
        _log.warning("action refused")
        return False

    def run(self, path: str, body: bytes = b"") -> str:
        """Do it, and the page to show next. A failure is a result of the page, named by its class only."""
        back, act = self._all()[path]
        with self._locks[back]:
            try:
                ok, text = act(parse_qs(body.decode("utf-8", "replace")))
            except Exception as exc:
                _log.warning("action failed")
                ok, text = False, f"It did not work ({type(exc).__name__})."
            self.last[back] = Result(ok, text, datetime.now(UTC).strftime("%H:%M:%S UTC"))
        return back

    def _all(self) -> dict[str, tuple[str, Act]]:
        found: dict[str, tuple[str, Act]] = {"/progress/cancel": ("/progress", self._cancel)}
        if self.context.check_model is not None:
            found["/config/check"] = ("/config", self._check)
        if self.context.inspector is not None:
            found["/inspector/on"] = ("/inspector", self._on)
            found["/inspector/off"] = ("/inspector", self._off)
        return found

    def _cancel(self, form: Form) -> tuple[bool, str]:
        if not self.cancel(form.get("run_id", [""])[0]):
            return False, "That file is not running any more."
        _log.info("run cancelled")
        return True, ""

    def _check(self, _: Form) -> tuple[bool, str]:
        assert self.context.check_model is not None  # noqa: S101  # type narrowing; see ``_all``
        ok, text = self.context.check_model()
        _log.info("model connection checked")
        return ok, text

    def _on(self, _: Form) -> tuple[bool, str]:
        assert self.context.inspector is not None  # noqa: S101  # type narrowing; see ``_all``
        self.context.inspector.turn_on()
        _log.info("inspector turned on")
        return True, ""

    def _off(self, _: Form) -> tuple[bool, str]:
        assert self.context.inspector is not None  # noqa: S101  # type narrowing; see ``_all``
        self.context.inspector.turn_off()
        _log.info("inspector turned off")
        return True, ""
