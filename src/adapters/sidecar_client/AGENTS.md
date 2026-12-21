---
description: "Sidecar client: the outbound ports of the core over the sidecar socket."
tags: [agents, sidecar_client]
timestamp: 2026-12-20T12:00:00Z
---

# sidecar_client

**Bottom line:** each class here is one outbound port that the core uses. It sends the call to the sidecar on a Unix socket. A failed call gives a stable `error_code` inside the time limit, and the client never tries it again.

## Why

The core process has no route out. The sidecar holds the model door and the run database ([sidecar/AGENTS.md](../sidecar/AGENTS.md)). The core keeps its ports, and a client takes the place of the in-process adapter.

## How

| File | What it holds |
|---|---|
| `link.py` | `SidecarLink`: one connection for each call, `hello` first, one time limit; `error_for` maps a code to an error |
| `query.py` | `SidecarConnection`: the part of a SQLite connection that the dashboard uses, over the `query` op; `SidecarServiceNotes`: logs, health notes and prune of a container service |
| `clients.py` | `SidecarVisionOCR`, `SidecarLanguageModel`, `SidecarEventSink`, `SidecarRunRecorder`, `SidecarRunLookup`, `SidecarReadinessCheck`, `SidecarRunCancels` and `SidecarLogResetter` |

- **Ports:** each client has the methods of its port in `application/ports/outbound.py`. The contract tests of `models/` and `telemetry/` run each client against a sidecar on a temporary socket.
- **Wiring:** `wiring.build_service` makes these clients when `ReaderConfig.sidecar_socket` is set, and calls `SidecarLink.hello` at start.
- **Input file:** `SidecarVisionOCR` and `SidecarLanguageModel` take `input_file`, the bytes of the input file. They put them first in the payload of each call and give their length in `input_bytes`. The sidecar hashes them and opens its evaluation route only for a listed digest.
- **Hello:** each call sends `hello` first. `SidecarLink.hello` lets a caller check the version at start. A version mismatch gives a `ConfigurationError` with `protocol_mismatch`.
- **Time limit:** each socket step of a call waits for at most `time_limit_s`. A model call sends the job time left from `left` as `deadline_s`. It waits for at most that time and `MARGIN_S`. `wiring.py` gives `job_scope.remaining` as `left`. A late sidecar gives `timeout`.
- **Cancel check:** `SidecarRunCancels.requested` gives `False` when the sidecar does not answer, as the local store does on a read error.
- **Sidecar down:** a missing socket or a closed connection gives `model_unavailable` for a model or readiness call. It gives `storage_error` for an event, a run, a cancel or a reset call.
- **Codes:** a refusal frame from the sidecar gives the error of its code. A known code keeps its error class, for example `ModelUnavailable`.
- **Imports:** this folder imports `adapters.sidecar.wire`, `application.ports`, `domain.kernel.errors` and `ops.frames`. It never imports `models/`, `httpx` or `wiring`.
- **Run:** `uv run pytest src/adapters/sidecar_client`: runs the tests of this folder.
- **Tests:** `src/adapters/sidecar_client/tests/`. The parse through the sidecar is in `tests/test_sidecar_parse.py`.
- **Open items:** [TODO.md](TODO.md).
