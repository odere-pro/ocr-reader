---
description: "Worker: the stdio and socket worker that a host app starts, with framed messages."
tags: [agents, worker]
timestamp: 2026-12-12T12:00:00Z
---

# worker

**Bottom line:** the worker. A host app sends framed jobs on stdio or a socket, and the worker returns framed results.

## Why

A host app can run the service without HTTP ([ADR 0006](../../../docs/adr/0006-one-service-three-interfaces.md)).

## How

| File | What it holds |
|---|---|
| `frames.py` | The frame format and `WorkerOptions` |
| `serve.py` | The job loop and its limits |
| `listen.py` | The socket listener |
| `__main__.py` | The entry point |

- **Frames:** a header over `MAX_HEADER_BYTES` is a `FrameError`.
- **Socket:** create the socket with `SOCKET_UMASK`.
- **Shutdown:** at exit `serve.py` points stdout and stderr at `os.devnull` and does not close it, because interpreter shutdown flushes and closes them. Ruff `SIM115` is off on that line.
- **Imports:** the worker is the one interface that imports `application.pipeline` (`plain_name`). The import-linter contract for the interfaces in `pyproject.toml` lists `adapters.worker.serve -> application.pipeline` in `ignore_imports`. Other interfaces import only `application.ports`.
- **Run:** `uv run pytest src/adapters/worker`: runs the tests of this folder.
- **Tests:** `src/adapters/worker/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
