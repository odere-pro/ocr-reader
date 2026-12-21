---
description: "API: the local HTTP API with Swagger, upload limits and problem responses."
tags: [agents, api]
timestamp: 2026-12-12T12:00:00Z
---

# api

**Bottom line:** the HTTP API. It takes an upload, runs the service and returns the report, on a loopback host only.

## Why

The API is one of the interfaces of one service ([ADR 0006](../../../docs/adr/0006-one-service-three-interfaces.md)).

## How

| File | What it holds |
|---|---|
| `app.py` | The FastAPI app, the body limit and the host check |
| `routes.py` | The routes |
| `upload.py` | Read an upload in chunks |
| `schemas.py` | The response models |
| `errors.py` | Problem responses |
| `status.py` | `HTTP_STATUS`: the HTTP status of each error code |
| `swagger/` | The local Swagger UI files |

- **Limits:** the body limit is `DEFAULT_MAX_UPLOAD`. A larger upload gets a problem response.
- **Text:** `tests/snapshots/openapi.json` pins the OpenAPI text.
- **Disconnect poll:** `routes.py` polls `request.is_disconnected()` every `DISCONNECT_POLL_S`, because the Asynchronous Server Gateway Interface (ASGI) has no disconnect event to wait on. Ruff `ASYNC110` is off on that line.
- **Run:** `uv run pytest src/adapters/api`: runs the tests of this folder.
- **Tests:** `src/adapters/api/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
