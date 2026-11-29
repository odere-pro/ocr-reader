"""The three things the dashboard does on a click, and the guards in front of them."""

from __future__ import annotations

import hmac
import logging
import secrets
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import parse_qs

from adapters.dashboard.context import DashboardContext
from adapters.dashboard.markup import esc

FORM = "application/x-www-form-urlencoded"
_log = logging.getLogger("ocr_reader.dashboard")


@dataclass(frozen=True)
class Result:
    """How the last click of a page ended."""

    ok: bool
    text: str
    at: str


def button(path: str, text: str, csrf: str) -> str:
    return (
        f'<form method="post" action="{esc(path)}"><input type="hidden" name="csrf" value="{esc(csrf)}">'
        f"<button>{esc(text)}</button></form>"
    )


def same_page(headers: Mapping[str, str]) -> bool:
    """Only a page of this very server may act: a form always sends ``Origin``, and it names host and port."""
    origin, site = headers.get("Origin"), headers.get("Sec-Fetch-Site")
    return origin == f"http://{headers.get('Host')}" and site in (None, "same-origin")


class Actions:
    def __init__(self, context: DashboardContext) -> None:
        self.context = context
        self.csrf = secrets.token_hex(32)
        self.last: dict[str, Result] = {}
        self._lock = threading.Lock()

    def has(self, path: str) -> bool:
        return path in self._all()

    def allowed(self, headers: Mapping[str, str], body: bytes) -> bool:
        sent = parse_qs(body.decode("utf-8", "replace")).get("csrf", [""])[0]
        if same_page(headers) and hmac.compare_digest(sent.encode(), self.csrf.encode()):
            return True
        _log.warning("action refused")
        return False

    def run(self, path: str) -> str:
        """Do it, and the page to show next. A failure is a result of the page, named by its class only."""
        back, act = self._all()[path]
        with self._lock:
            try:
                ok, text = act()
            except Exception as exc:  # shown to the user, without its text: it can name paths
                _log.warning("action failed")
                ok, text = False, f"It did not work ({type(exc).__name__})."
            self.last[back] = Result(ok, text, datetime.now(UTC).strftime("%H:%M:%S UTC"))
        return back

    def _all(self) -> dict[str, tuple[str, Callable[[], tuple[bool, str]]]]:
        found: dict[str, tuple[str, Callable[[], tuple[bool, str]]]] = {}
        if self.context.check_model is not None:
            found["/config/check"] = ("/config", self._check)
        if self.context.inspector is not None:
            found["/inspector/on"] = ("/inspector", self._on)
            found["/inspector/off"] = ("/inspector", self._off)
        return found

    def _check(self) -> tuple[bool, str]:
        assert self.context.check_model is not None  # noqa: S101  # type narrowing; see ``_all``
        ok, text = self.context.check_model()
        _log.info("model connection checked")
        return ok, text

    def _on(self) -> tuple[bool, str]:
        assert self.context.inspector is not None  # noqa: S101  # type narrowing; see ``_all``
        self.context.inspector.turn_on()
        _log.info("inspector turned on")
        return True, ""

    def _off(self) -> tuple[bool, str]:
        assert self.context.inspector is not None  # noqa: S101  # type narrowing; see ``_all``
        self.context.inspector.turn_off()
        _log.info("inspector turned off")
        return True, ""
