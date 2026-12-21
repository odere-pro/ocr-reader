from __future__ import annotations

import itertools
import json
import sqlite3
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, cast

from adapters.sidecar.wire import PRUNE, QUERY, SERVICE_SEEN, body_of
from adapters.sidecar_client.clients import SidecarEventSink, SidecarRunCancels
from adapters.sidecar_client.link import SidecarLink
from domain.kernel.errors import OcrReaderError, StorageFailed


class RemoteRow(tuple[Any, ...]):
    names: tuple[str, ...]

    def __new__(cls, values: Sequence[Any], names: tuple[str, ...]) -> RemoteRow:
        row = super().__new__(cls, values)
        row.names = names
        return row

    def keys(self) -> list[str]:
        return list(self.names)

    def __getitem__(self, key: Any) -> Any:  # type: ignore[override]
        if isinstance(key, str):
            return tuple.__getitem__(self, self.names.index(key))
        return tuple.__getitem__(self, key)


class RemoteCursor:
    def __init__(self, names: tuple[str, ...], rows: list[list[Any]]) -> None:
        self.description = [(name, None, None, None, None, None, None) for name in names] or None
        self._rows: Iterator[RemoteRow] = iter([RemoteRow(row, names) for row in rows])

    def fetchone(self) -> RemoteRow | None:
        return next(self._rows, None)

    def fetchall(self) -> list[RemoteRow]:
        return list(self._rows)

    def fetchmany(self, size: int = 1) -> list[RemoteRow]:
        return list(itertools.islice(self._rows, size))

    def __iter__(self) -> Iterator[RemoteRow]:
        return self._rows


class SidecarConnection:
    def __init__(self, link: SidecarLink) -> None:
        self.link = link

    def execute(self, sql: str, args: Sequence[Any] | Mapping[str, Any] = ()) -> RemoteCursor:
        sent = dict(args) if isinstance(args, Mapping) else list(args)
        try:
            found = self.link.call(QUERY, {"sql": sql, "args": sent}, down=StorageFailed)
        except OcrReaderError as exc:
            raise sqlite3.OperationalError(str(exc)) from exc
        body = body_of(found)
        if isinstance(body.get("error"), str):
            raise sqlite3.OperationalError(body["error"])
        return RemoteCursor(tuple(body.get("columns", [])), json.loads(found.payload or b"[]"))

    def set_authorizer(self, *_: Any) -> None:
        return None

    def set_progress_handler(self, *_: Any) -> None:
        return None

    def close(self) -> None:
        return None

    def __enter__(self) -> SidecarConnection:
        return self

    def __exit__(self, *_: object) -> None:
        return None


class SidecarServiceNotes:
    def __init__(self, link: SidecarLink) -> None:
        self.link, self.events = link, SidecarEventSink(link)

    def emit(self, event: str, **fields: Any) -> None:
        self.events.emit(event, **fields)

    def service_seen(self, name: str, *, ok: bool, detail: str = "") -> None:
        self.link.call(SERVICE_SEEN, {"name": name, "ok": ok, "detail": detail}, down=StorageFailed)

    def prune(self, days: int) -> None:
        self.link.call(PRUNE, {"days": days}, down=StorageFailed)


def dashboard_store(path: Path | str) -> dict[str, Any]:
    link = SidecarLink(path)
    return {
        "connect": lambda: cast(sqlite3.Connection, SidecarConnection(link)),
        "cancel": SidecarRunCancels(link).request,
    }
