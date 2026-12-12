"""``python -m adapters.container api | mcp | dash | edge | health [service]``.

Only here a server binds every interface: inside a container that is the one way to reach a published port, and the
port is published on the host's loopback. It refuses to run anywhere else.

A broken database shows in the check itself. The text of an exception can name paths or content, so the log
keeps only its class.
"""

from __future__ import annotations

import logging
import os
import signal
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from adapters.container.health import INSPECTOR_PORT, PORTS, healthy

if TYPE_CHECKING:
    from adapters.dashboard.context import DashboardContext
    from adapters.telemetry.sqlite import SqliteRunStore
    from wiring import ReaderConfig

CONTAINER_ENV = "OCR_READER_CONTAINER"
DATA_DIR_ENV, WORK_DIR_ENV = "OCR_READER_DATA_DIR", "OCR_READER_WORK_DIR"
MCP_PEER_ENV = "OCR_READER_MCP_PEER"
CONTROL_DIR_ENV = "OCR_READER_CONTROL_DIR"
BIND = "0.0.0.0"  # noqa: S104  (inside the container only, see above)
RETENTION_DAYS = 30
CHECK_EVERY_S = 30.0
FAILED_CHECKS_TO_EXIT = 4
PRUNE_EVERY_S = 24 * 3600.0
EDGE = "edge"
EXIT_USAGE, EXIT_UNHEALTHY = 64, 70
QUIET_LOGGERS = ("httpx", "httpcore", "asyncio")


def container_config() -> ReaderConfig:
    from wiring import ReaderConfig

    data = Path(os.environ.get(DATA_DIR_ENV, "/data"))
    work = Path(os.environ.get(WORK_DIR_ENV, "/tmp"))  # noqa: S108  (the container's own size-capped tmpfs)
    return ReaderConfig(
        provider="none",
        offline_guard=True,
        content_free_log=True,
        learn_recipes=False,
        keep_files="never",
        out_dir=work / "jobs",
        recipes_dir=work / "recipes",
        run_db=data / "ocr-reader.db",
    )


def _run_db(config: ReaderConfig) -> Path:
    return config.run_db or config.out_dir / "ocr-reader.db"


def _log_to(store: SqliteRunStore) -> None:
    from adapters.telemetry.logs import EventLogHandler

    root = logging.getLogger()
    root.handlers = [EventLogHandler(store)]
    root.setLevel(logging.INFO)
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


def watch(
    service: str,
    store: SqliteRunStore,
    *,
    check: Callable[[str], bool] = healthy,
    leave: Callable[[int], object] = os._exit,
    pause: Callable[[float], object] = time.sleep,
    rounds: int | None = None,
) -> None:
    """Check the service, note the result where the dashboard shows it, and end the process once it stays broken:
    Docker restarts a container that exits, never one that is only unhealthy."""
    failed, last_prune, done = 0, 0.0, 0
    while rounds is None or done < rounds:
        pause(CHECK_EVERY_S)
        done += 1
        ok = check(service)
        failed = 0 if ok else failed + 1
        try:
            store.service_seen(service, ok=ok, detail="" if ok else f"{failed} failed checks in a row")
            if time.monotonic() - last_prune > PRUNE_EVERY_S or not last_prune:
                store.prune(RETENTION_DAYS)
                last_prune = time.monotonic()
        except Exception:
            logging.getLogger("ocr_reader.container").warning("health note not stored")
        if failed >= FAILED_CHECKS_TO_EXIT:
            leave(EXIT_UNHEALTHY)
            return


def _api(config: ReaderConfig) -> None:
    import uvicorn

    from adapters.api.app import create_app

    app = create_app(config=config)
    uvicorn.run(app, host=BIND, port=PORTS["api"], log_config=None, server_header=False, timeout_graceful_shutdown=8)


def _mcp(config: ReaderConfig) -> None:
    from adapters.mcp.core import run_server, server_for

    peer = os.environ.get(MCP_PEER_ENV, "")
    run_server(server_for(config, [], host=BIND, port=PORTS["mcp"], peer=peer), "streamable-http")


def dash_context(config: ReaderConfig) -> DashboardContext:
    from adapters.container.inspector import FileSwitch
    from adapters.dashboard.context import DashboardContext, local_url

    return DashboardContext(
        api_docs=local_url(os.environ.get("OCR_READER_API_PORT"), PORTS["api"], "/docs"),
        config=config,
        config_source="the container image",
        config_change="They are fixed in the image.",
        inspector=FileSwitch(Path(os.environ.get(CONTROL_DIR_ENV, "/control"))),
        inspector_url=local_url(os.environ.get("OCR_READER_INSPECTOR_PORT"), INSPECTOR_PORT, "/"),
    )


def _dash(config: ReaderConfig) -> None:
    from adapters.dashboard import serve

    server = serve(_run_db(config), host=BIND, port=PORTS["dash"], allow_wildcard=True, context=dash_context(config))
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown).start())
    server.serve_forever()


SERVICES: dict[str, Callable[[ReaderConfig], None]] = {"api": _api, "mcp": _mcp, "dash": _dash}


def _service_file() -> Path:
    return Path(os.environ.get(WORK_DIR_ENV, "/tmp")) / "service"  # noqa: S108  (the container's own tmpfs)


def _running_service() -> str:
    """The service this container was started as: one image runs any of them, so its health check asks."""
    try:
        return _service_file().read_text()
    except OSError:
        return ""


def _forward() -> int:
    from adapters.container import edge

    _service_file().write_text(EDGE)
    print("ocr-reader edge: forwarding", flush=True)
    edge.main()
    return 0


def _serve(service: str) -> int:
    from adapters.telemetry.sqlite import SqliteRunStore

    config = container_config()
    try:
        _service_file().write_text(service)
        store = SqliteRunStore(_run_db(config))
        _log_to(store)
        threading.Thread(target=watch, args=(service, store), daemon=True).start()
        print(f"ocr-reader {service}: listening on port {PORTS[service]}", flush=True)
        SERVICES[service](config)
        return 0
    except Exception as exc:
        print(f"ocr-reader {service}: stopped: {type(exc).__name__}", file=sys.stderr, flush=True)
        return 1


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] == "health" and len(args) <= 2:
        return 0 if healthy(args[1] if len(args) == 2 else _running_service()) else 1
    if len(args) != 1 or args[0] not in (*SERVICES, EDGE):
        print("usage: python -m adapters.container api | mcp | dash | edge | health [service]", file=sys.stderr)
        return EXIT_USAGE
    if os.environ.get(CONTAINER_ENV) != "1":
        print("refused: this entry point binds every interface and is for the container image", file=sys.stderr)
        return EXIT_USAGE
    return _forward() if args[0] == EDGE else _serve(args[0])
