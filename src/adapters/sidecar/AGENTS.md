---
description: "Sidecar: the process that holds the model door and the run database, and serves them on a Unix socket with versioned frames."
tags: [agents, sidecar]
timestamp: 2026-12-20T12:00:00Z
---

# sidecar

**Bottom line:** the sidecar serves the model calls, the events, the run records, the run lookup and the readiness check on one Unix socket. Each call has one try and one time limit, then a stable `error_code`.

## Why

The sidecar is the only process with a route to the model host. The core process talks to it through a socket and has no route out. The model door, the frame protocol and the socket checks come from `ops/` ([ops/AGENTS.md](../../ops/AGENTS.md)).

## How

| File | What it holds |
|---|---|
| `wire.py` | The op names, `SOCKET_ENV`, `DEFAULT_SOCKET` and the frame headers of a request, an answer and a refusal |
| `handlers.py` | `Handlers`: one handler for each op; `ModelDoor`: each model call goes through `ops.gateway.Gateway` |
| `serve.py` | `SidecarServer` and `start_sidecar`: the socket, its mode and the frame loop of one connection |
| `settings.py` | `SidecarSettings`: the model and run settings that the sidecar reads from the shared config file |
| `build.py` | `build_sidecar`: the model clients, the `DigestGuard` and the run database from `SidecarSettings` |
| `run.py` | `main`: the start, the `--ping` health mode and the SIGTERM stop |
| `__main__.py` | `python -m adapters.sidecar` |

- **Ops:** `ping`, `hello`, `vision_ocr`, `language_model`, `event`, `record_run`, `lookup_run` and `ready`. The first frame of a connection must be `hello`. An other first frame, an unknown op or a bad body gives `invalid_request`.
- **Frames:** `ops.frames` with `FramesConfig`. A frame of an other version gives `protocol_mismatch`, and the connection stops.
- **Codes:** a handler error with a code gives a refusal frame with that code. An other error gives `internal`. The sidecar never stops on a bad frame.
- **Model door:** `ModelDoor.run` sends each model call through the `app` route of `ops.gateway.Gateway`. The gateway holds the loopback route check, the one concurrency gate and the one time limit. A late call gives `timeout`. No handler tries a call again.
- **Socket:** `OCR_SIDECAR_SOCKET` gives the path. The default is `DEFAULT_SOCKET` in `wire.py`. `SidecarServer.start` makes the socket with mode `0660` and checks it with `ops.secure.check_socket`.
- **Health:** `python -m adapters.sidecar --ping` sends `hello` and `ping`. It exits 0 on an answer and 69 when no sidecar answers. It prints no document text.
- **Stop:** on SIGTERM, `SidecarServer.close` stops new connections and waits for each open call. A connection waits for a frame for at most the time limit.
- **Exit codes:** 0 after a stop, 69 for a failed ping, 78 for a bad argument or a bad configuration.
- **Configuration:** `OCR_READER_CONFIG` gives the shared TOML file. `SidecarSettings.from_toml` reads only its own keys. Its defaults are the same as `ReaderConfig` (`src/adapters/sidecar/tests/test_sidecar_image.py`).
- **Image:** the sidecar image holds only the `banks`, `store`, `models` and `telemetry` adapters, `ops`, `domain`, `application` and `security.py`. The sidecar never imports `wiring` or an other adapter. `src/adapters/sidecar/tests/test_sidecar_image.py` checks the import closure.
- **Secrets:** `run.py` reads `ROUTER_API_KEY` from the environment at start and gives it to the gateway. A key is never in a frame or a log.
- **Tests:** `src/adapters/sidecar/tests/running.py` starts a sidecar on a temporary socket with fake handlers. The contract tests of `models/` and `telemetry/` use it.
- **Run:** `uv run pytest src/adapters/sidecar`: runs the tests of this folder.
- **Open items:** [TODO.md](TODO.md).
