"""``EventSink`` adapters. Events carry ids, stages, timings and counts — never document contents.

The logger is silent unless the host configures logging, because this is a library. Events that end in
``.failed``, ``.error`` or ``.aborted`` log as errors. Keys whose values are raw document text (payee,
counterparty) are hashed and never logged as is. Keys that are identifiers or digests stay as they are,
because a long run of digits in a run id is not an account number. A value that already starts with
``sha256:`` was hashed upstream, so the hash is idempotent. Telemetry must never break a job.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from application.untrusted import mask_numbers

logger = logging.getLogger("ocr_reader")
logger.addHandler(logging.NullHandler())

ERROR_SUFFIXES = (".failed", ".error", ".aborted")


_TEXT_KEYS = frozenset({"payee", "counterparty", "merchant", "description", "text", "memo"})
_ID_KEYS = frozenset({"ts", "created"})


def _is_id_key(key: str) -> bool:
    return key in _ID_KEYS or key.endswith(("_id", "sha256", "_at"))


def redact_value(key: str, value: Any) -> Any:
    """Hash raw payee/counterparty text; mask IBANs, card and account numbers in any other string. Recursive."""
    if isinstance(value, dict):
        return {k: redact_value(str(k), v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_value(key, v) for v in value]
    if isinstance(value, str) and not _is_id_key(key):
        if key.lower() in _TEXT_KEYS:
            if value.startswith("sha256:"):
                return value
            return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]
        return mask_numbers(value)
    return value


def redact_fields(fields: dict[str, Any]) -> dict[str, Any]:
    return {k: redact_value(k, v) for k, v in fields.items()}


def with_correlation(fields: dict[str, Any]) -> dict[str, Any]:
    """Every line carries ``run_id`` and ``trace_id`` (``None`` when the caller has none)."""
    return {"run_id": None, "trace_id": None, **fields}


class JsonFormatter(logging.Formatter):
    def __init__(self, *, redact: bool = True) -> None:
        super().__init__()
        self.redact = redact

    def format(self, record: logging.LogRecord) -> str:
        fields = with_correlation(getattr(record, "fields", {}))
        payload = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "event": record.getMessage(),
            **(redact_fields(fields) if self.redact else fields),
        }
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_json_logging(path: Path | str | None = None, level: int = logging.INFO, *, redact: bool = True) -> None:
    """Opt-in JSON-lines logging for the ``ocr_reader`` logger (file or stdout). The host app may do its own."""
    handler: logging.Handler
    if path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(path, encoding="utf-8")
    else:
        handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(redact=redact))
    logger.addHandler(handler)
    logger.setLevel(level)


class LoggingEventSink:
    """Events → stdlib logging (so they follow the host app's logging setup)."""

    def emit(self, event: str, **fields: Any) -> None:
        level = logging.ERROR if event.endswith(ERROR_SUFFIXES) else logging.INFO
        logger.log(level, event, extra={"fields": redact_fields(fields)})


class JsonlEventSink:
    def __init__(self, path: Path | str, *, redact: bool = True) -> None:
        self.path = Path(path)
        self.redact = redact

    def emit(self, event: str, **fields: Any) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fields = with_correlation(fields)
        line = {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "event": event,
            **(redact_fields(fields) if self.redact else fields),
        }
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")


class MultiEventSink:
    def __init__(self, *sinks: Any) -> None:
        self.sinks = sinks

    def emit(self, event: str, **fields: Any) -> None:
        for sink in self.sinks:
            try:
                sink.emit(event, **fields)
            except Exception:
                logger.debug("event sink failed", exc_info=True)


class RecordingEventSink:
    """Keeps events in memory (tests)."""

    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    def emit(self, event: str, **fields: Any) -> None:
        self.events.append((event, fields))

    def names(self) -> list[str]:
        return [e for e, _ in self.events]
