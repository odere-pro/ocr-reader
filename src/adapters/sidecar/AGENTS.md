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
| `store_ops.py` | `StoreOps`: the `query`, `service_seen` and `prune` ops on the run database; a query is read-only, with no `ATTACH`, 3.0 s and `QUERY_ROWS` rows |
| `build.py` | `build_sidecar`: the model clients, the `DigestGuard`, the evaluation route clients and the run database from `SidecarSettings` |
| `routes.py` | `EvalRoute`, `EvalSetup`, `load_routes` and `load_digests`: the `use: eval` routes of `docs/compliance/models.yaml` and the synthetic digest lists |
| `run.py` | `main`: the start, the `--ping` health mode and the SIGTERM stop |
| `__main__.py` | `python -m adapters.sidecar` |

- **Provider:** `OCR_READER_PROVIDER` sets the provider; `run.py` reads it with `with_environment`. With `none`, the model ports refuse with `model_unavailable` and readiness skips the model server.
- **Readiness:** each check runs on its own. A failed `run_db` check gives `storage_error`; any other failed check gives `model_unavailable`.

- **Ops:** `ping`, `hello`, `vision_ocr`, `language_model`, `event`, `record_run`, `lookup_run`, `ready`, `active_runs`, `cancel_run`, `cancel_requested` and `reset_log`. The first frame of a connection must be `hello`. An other first frame, an unknown op or a bad body gives `invalid_request`.
- **Frames:** `ops.frames` with `FramesConfig`. A frame of an other version gives `protocol_mismatch`, and the connection stops.
- **Codes:** a handler error with a code gives a refusal frame with that code. An other error gives `internal`. The sidecar never stops on a bad frame.
- **Model door:** `ModelDoor.run` sends each model call through `ops.gateway.Gateway`. A model `id` of a `use: eval` route goes to that route. Each other model goes to the `app` route. The gateway holds the route check, the one concurrency gate, the one time limit and the token count of the provider call. A late call gives `timeout`. No handler tries a call again.
- **Deadline:** a model frame can carry `deadline_s`, the job time left. The gateway then uses the smaller of that and its own limit.
- **One gate:** the model ports get `NO_GATE`, so `_ModelGate` does not gate a sidecar call.
- **Socket:** `OCR_SIDECAR_SOCKET` gives the path. The default is `DEFAULT_SOCKET` in `wire.py`. `SidecarServer.start` makes the socket with mode `0660` and checks it with `ops.secure.check_socket`.
- **Health:** `python -m adapters.sidecar --ping` sends `hello` and `ping`. It exits 0 on an answer and 69 when no sidecar answers. It prints no document text.
- **Stop:** on SIGTERM, `SidecarServer.close` stops new connections and waits for each open call. A connection waits for a frame for at most the time limit.
- **Exit codes:** 0 after a stop, 69 for a failed ping, 78 for a bad argument or a bad configuration.
- **Configuration:** `OCR_READER_CONFIG` gives the shared TOML file. `SidecarSettings.from_toml` reads only its own keys. Its defaults are the same as `ReaderConfig`, except `profile`, which only the sidecar has (`src/adapters/sidecar/tests/test_sidecar_image.py`).
- **Data folder:** when `OCR_READER_DATA_DIR` is set, `with_data_dir` in `run.py` puts `out_dir` and the run database in that folder. A `run_db` in the configuration file stays. The container sets the variable to its `/data` volume.
- **Image:** the sidecar image holds only the `banks`, `store`, `models` and `telemetry` adapters, `ops`, `domain`, `application` and `security.py`. The sidecar never imports `wiring` or an other adapter. `src/adapters/sidecar/tests/test_sidecar_image.py` checks the import closure.
- **Evaluation route:** `profile` in `SidecarSettings` is `app` (the default) or `eval`. The route opens only on `eval`, and only for a listed SHA-256 that the sidecar computes from the frame. It hashes the first `input_bytes` bytes of the payload, or else the image of a `vision_ocr` call. The sidecar does not use the `input_sha256` of the body. Else `model_route_refused`, and no call leaves ([docs/security.md](../../../docs/security.md)). `src/adapters/sidecar/tests/test_eval_route.py` holds the tests.
- **Secrets:** `run.py` reads `ROUTER_API_KEY` and `ROUTER_BASE_URL` from the environment once, at start. On the `eval` profile, `build_sidecar` calls `Gateway.missing_keys` at start. A route with no key raises `RouteKeyMissing`, and `run.py` exits 78 with the route name and no key value. A key is never in a frame, a log, an error or a repr.
- **Tests:** `src/adapters/sidecar/tests/running.py` starts a sidecar on a temporary socket with fake handlers. The contract tests of `models/` and `telemetry/` use it.
- **Run:** `uv run pytest src/adapters/sidecar`: runs the tests of this folder.
- **Open items:** [TODO.md](TODO.md).
