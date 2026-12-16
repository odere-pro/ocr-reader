---
description: "Containers: the worker, server and inspector images and how to run them."
tags: [runbook, docs]
timestamp: 2026-12-06T22:22:04Z
---

# Containers: worker and servers

Three images come from one `Dockerfile`. The `worker` image reads files for a host app over stdio. The `server` image runs the API with Swagger, MCP and the dashboard. The `inspector` image runs the MCP Inspector. See [ADR 0010](adr/0010-out-of-process-reader.md) and [ADR 0012](adr/0012-dashboard-actions-and-inspector.md).

## Quickstart

```bash
make image                                       # the three images
docker compose up -d --wait                      # API, MCP, dashboard, edge, inspector
curl -F file=@samples/formats/hb_export.csv http://127.0.0.1:8000/v1/statements/parse
docker compose down                              # -v also deletes the run log
make image-test                                  # needs Docker; outside make check
make image-scan                                  # trivy, and one SBOM per image in out/
```

## What runs where

| Service | Address | Network | Health check |
|---|---|---|---|
| `worker` | stdin and stdout | none | the file `alive` in `/tmp` is at most 30 s old |
| `api` | `127.0.0.1` port 8000, Swagger at `/docs` | internal | `GET /health/ready` |
| `mcp` | `127.0.0.1:8090/mcp` | internal | MCP handshake, then session end |
| `dash` | `127.0.0.1` port 8770 | internal | `GET /health` |
| `inspector` | `127.0.0.1` port 6274 | internal, with `mcp` | the file `status.json` in `/control` is at most 10 s old |
| `edge` | publishes the four ports | internal and published | its ports listen |

- **No model:** scans and photos fail with `model_unavailable`. `use_agents` and learned recipes are off.
- **Edge:** Docker cannot publish a port of an internal network. The edge forwards bytes, reads no document and has no volume. It listens on the published network only, so no server reaches another through it.
- **Other ports:** set `OCR_READER_API_PORT`, `OCR_READER_MCP_PORT`, `OCR_READER_DASH_PORT`, `OCR_READER_INSPECTOR_PORT`.
- **MCP server:** it takes base64 only, never a path.
- **Other tag:** `make image TAG=x` builds, and `OCR_READER_TAG=x docker compose up` runs, images of that tag.
- **Dashboard port:** 8770 here, 8771 on the host. 8765 and 8766 belong to Budget Buddy. A page it saved in the browser answers there, whatever server runs.

## MCP Inspector

- **Open:** it starts with the other services. Click `MCP Inspector` in the dashboard, or open `http://127.0.0.1:6274`.
- **Turn off:** `http://127.0.0.1:8770/inspector`, also linked on the `Config` page. It stays off while the dashboard container runs. A start of the whole stack starts it again.
- **Host dashboard:** its `MCP Inspector` link opens the same address when something listens there.
- **Switch:** the dashboard writes the file `inspector.json` in `/control`. `docker/inspector/supervisor.mjs` starts the process. Turning off ends the container, and Docker starts it again with the Inspector off.
- **Contained:** it can run any command. So it has no `/data` and no route out, and it reaches `mcp` only. `mcp` can reach it too.
- **Token:** the Inspector makes a new one at each start and puts it in its own page. Any program of this user can read it while it is on.
- **Address:** the Inspector binds a plain address of its container. To bind every interface, the Inspector must turn off its own safety check.
- **Control volume:** a tmpfs of 1 MB and 64 files. The Inspector can write any file there, so the volume has a size limit.
- **Control files:** the supervisor reads a plain file only, because a planted pipe never answers. A request that it cannot read counts as none. Only a whole `off` keeps the Inspector off at a start.
- **Output:** the supervisor drops the output of the Inspector, because its first lines name the token. Turning off kills the whole process group.
- **Pinned:** `docker/inspector/package-lock.json` names each package by hash. Install scripts never run.

## Worker protocol

```text
request   4-byte big-endian length | JSON header | size bytes of file
response  4-byte big-endian length | JSON
```

- **Start:** `docker/run-worker.sh`. It holds every flag, `--init` included: process 1 ignores the kill timer. It never pulls an image. `OCR_READER_WORKER_IMAGE` names another one. Extra arguments go to `docker run`, for example `--name`.
- **Socket:** `docker compose -f compose.worker.yaml up -d` serves the same frames on the socket `reader.sock` of the volume `reader-socket`, for a host app in a container.
- **One connection:** the container ends with each connection, and Docker starts a clean one. The socket is gone while a connection is open. A host app tries again for some seconds.
- **Socket access:** the owner and group 65532. The host app mounts the volume read-only. The container has no network.
- **Header:** `protocol` (`1`), `id`, `op` (`hello` or `parse`), `size`, `filename`, `options`. The worker refuses unknown fields.
- **Options:** `pages`, `day_first`, `default_currency`, `timeout_s` (default 60, at most 300), `reply`. `reply` is `report` (default) or `csv`.
- **Older image:** it does not know `reply` and refuses the header. A host sends `reply` only to an image that has it.
- **Reply:** `protocol`, `id`, `schema_version`, `ok`. A parse adds `report`, `metadata` and `csv`. A refused job adds `error` with a code of [errors.md](errors.md).
- **CSV reply:** with `reply` `csv`, a parse adds `csv`, `metadata`, `source_columns` and `pending_rows`. It has no `report`.
- **CSV columns:** the standard columns. Then come `bank_key`, `description_raw`, `account_number` and `raw`. `raw` is a JSON list with one cell per `source_columns` entry.
- **Quote rule:** `_safe_text` in `src/domain/checks/export/export.py` quotes a text cell. It puts one `'` in front when the text, after any leading `'` characters, runs as a formula. The test skips whitespace and invisible characters, and reads a fullwidth sign as its plain form. The signs are `=`, `+`, `-`, `@`, and a tab, carriage return or newline at the start.
- **Undo the quote:** drop one leading `'`, and only when quoting the rest gives the cell back. The function `plain_text` in `src/domain/checks/export/export.py` does this. A text that starts with `'` and has no formula behind it stays as it is.
- **Failed file:** `ok` is `false` and `metadata.error_code` names the reason. The worker goes on.
- **Bad frame:** the worker ends with exit code 65. It never looks for the next frame.
- **Deadline:** 5 s after the job limit the process ends, native code included. The host sees the end of the stream.
- **End:** exit code 0 at the end of stdin or after 50 files, 78 for a configuration error. Start a new one for the next file.
- **Silence:** stdout carries frames only. Stderr carries fixed words, never document text, names or numbers.

## Logs

- **Database:** runs, events, server logs and health notes are in SQLite on the volume `runs` (the file `ocr-reader.db` in `/data`).
- **No document content:** `adapters/telemetry/private.py` names what it can write. A new field stays out until that file names it.
- **Log lines:** the message template without its arguments. An access line has method, path without query, and status. A crash is its class only. See `adapters/telemetry/logs.py`.
- **Host tool:** `ocr-reader servers status` names a port that a container holds, and the command to restart it.
- **Reset:** `DELETE /v1/logs` of the API. See [interfaces.md](interfaces.md).
- **Retention:** 30 days.
- **Job files:** the newest 20 jobs on a tmpfs, gone at a restart.
- **Worker runs:** the worker keeps nothing. Start `docker/run-worker-logged.py` in place of `run-worker.sh`. It starts `run-worker.sh` from its own folder with a fixed argument list and no shell. It sends each reply's `metadata` to `POST /v1/runs` on this machine. The dashboard shows the run. The run store takes at most 10000 of these runs.
- **Host runs:** `ocr-reader parse --share-run` sends a run of the host, scans included. `ocr-reader share-runs` sends the earlier ones. Set `OCR_READER_SHARE_RUN=1` to share every run.
- **Not encrypted:** the database file is plain. The rules above are what keeps it harmless.

## Hardening

- **All images:** uid 65532, read-only root, all capabilities dropped, `no-new-privileges`, default seccomp, pid, memory and CPU limits, no shell.
- **Servers:** no route out, and no route to each other. `docker/image_test.py` proves it from inside.
- **Edge:** has a route out, because Docker Desktop ignores the setting that closes it.
- **No login:** any process of this user can call the local ports, as with the servers on the host.
- **Health:** a server whose check fails for 2 minutes ends, and `restart: unless-stopped` starts it again.
- **Supply chain:** base images by digest, wheels by hash from `uv.lock`, Swagger UI files by SHA-256.
- **Scan gap:** trivy does not see the standalone CPython. Raise its version in `Dockerfile` by hand.

## Size and speed

Measured on an M1 with Docker Desktop. `docker/image_test.py` holds wider limits for a busy machine.

| What | Value |
|---|---|
| `worker` image, unpacked | 126 MB |
| `server` image, unpacked | 136 MB |
| `inspector` image, unpacked (test limit, not a measurement) | 320 MB |
| `docker run` to the first `hello` reply | 0.7 s |
| CSV, warm worker, best of 10 | 12 ms |
| Worker memory after mixed files | 54 MB |

- **Base:** distroless with a standalone CPython. The slim Python base gave about 215 MB for the worker.

## See also

- **Host app:** [budget-buddy.md](budget-buddy.md)
- **Rules:** [security.md](security.md), [limits.md](limits.md)
