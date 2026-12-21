---
description: "System design: five diagrams of the core and sidecar images, the data flow, the model call, the module layout and a sidecar that is down."
tags: [design, docs]
timestamp: 2026-12-21T12:00:00Z
---

# System design

This guide shows the system in five diagrams. The files are hand-written Scalable Vector Graphics (SVG) files in `docs/diagrams/`.

## Quickstart

```bash
uv run pytest -q tests/test_system_design_diagrams.py   # each SVG parses, each drawn component exists
make lint-layers                                        # the import contracts of the module layout
```

## Target architecture

The core image parses files and has no route out. The sidecar image holds the only route out, to Ollama on the host loopback.

![Target architecture: the core image, the sidecar image and the only route out](diagrams/target-architecture.svg)

- **Core:** `cli`, `api`, `mcp`, `worker` and `dashboard` call one `ParseStatementService`. The core image holds no model client and no `ops/gateway`.
- **Socket:** `sidecar_client` sends frames on `sidecar.sock`. Each call has one try and one time limit.
- **Sidecar:** `ops/frames`, `ops/secure`, `ops/gateway`, `ops/observe`, the run database and the `ready` op run here.
- **Route out:** only the network `egress` has a route out. The gateway allows a host on `allowed_hosts` only.
- **Provider in compose:** the app sidecar sets `OCR_READER_PROVIDER=none`. Scans then fail with `model_unavailable`.
- **Evaluation route:** only `sidecar-eval` of the `eval` profile gets `ROUTER_API_KEY`. It calls OpenRouter only for a listed synthetic SHA-256.
- **Results:** every gate passed gives `ok`. A failed gate gives `needs_review` with reasons. A bad file or a failed call gives `failed` with a stable `error_code`.
- **No resilience layer:** no retry, no backoff, no circuit breaker and no fallback model. `tests/test_ops_rules.py` holds this.

## Path of one file

A recipe hit makes no model call. The model reads only scans, photos and new layouts.

![Path of one file: one file from the caller to the report and the run record](diagrams/data-flow.svg)

- **Sniff:** `sniff()` in `src/adapters/readers/detect.py` decides the file type from the bytes, not the name.
- **Recipe:** a stored recipe or a column alias maps the table. A new layout gets a recipe draft with at most 2 revisions.
- **Model read:** `src/application/pipeline/extract/zoom_read.py` reads the whole page, then zoom bands. A `native` or `retry` read runs only to break a tie.
- **Vote:** `vote` in `src/domain/tables/document/reading_vote.py` keeps the majority of each text cell.
- **Gates:** `src/domain/checks/gates/gates.py` joins the gates. `model_text_verified` flags rows from a page that the model read with no text layer.
- **Record:** the export stage sends `record_run` to the sidecar. The run record holds IDs, codes, counts and times, never document text.

## Model call

One vision call goes from the core through the sidecar to Ollama. A failure gives one stable code and no second try.

![Model call: one vision call from the core to Ollama, and its failure codes](diagrams/model-call.svg)

- **Client wait:** `SidecarLink.wait_s` waits the smaller of `time_limit_s` and the job time left plus `MARGIN_S` (1 s).
- **Handshake:** each call sends `hello` first. Another protocol version gives `protocol_mismatch`.
- **Gateway:** `Gateway.call` in `src/ops/gateway/door.py` checks the route, holds one gate and sets one time limit.
- **Codes:** each code is a member of `Code` in `src/domain/kernel/errors/codes.py`. The diagram lists the cause of each code.

## Module layout

The layers import inward. The domain groups import down. The core never imports `ops`.

![Module layout: the three layers, the domain groups, ops and the import contracts](diagrams/module-layout.svg)

- **Layers:** `adapters` imports `application`, and `application` imports `domain`. See [ADR 0002](adr/0002-ports-and-adapters.md).
- **Domain groups:** `checks`, then `statement`, then `tables`, then `kernel`. See [ADR 0014](adr/0014-foundations-and-domain-groups.md).
- **Ops:** an `ops` module imports no app package. Only `sidecar` and `sidecar_client` use it. See [ADR 0015](adr/0015-sidecar-image-for-operations.md).
- **Contracts:** `[tool.importlinter]` in `pyproject.toml` holds the 9 contracts. `make lint-layers` runs them.

## Sidecar down

A missing or late sidecar gives `status=failed` with a stable `error_code`. The core never hangs.

![Sidecar down: a missing or late sidecar gives status=failed with a stable error_code](diagrams/sidecar-down.svg)

- **At start:** `build_service` calls `SidecarLink.hello`. No socket gives `model_unavailable`, and the service does not start.
- **Start order:** compose starts `core` and `mcp` after a healthy sidecar. `python -m adapters.sidecar --ping` exits 0 or 69.
- **After start:** a stopped sidecar gives `model_unavailable` at once. A late sidecar gives `timeout` when `wait_s` ends.
- **Run actions:** a run record or a reset gives `storage_error`. A recorder failure never fails the job. A cancel check says no.

## Diagram rules

- **Edit by hand:** change the SVG text. Do not add a build tool, a font or a script.
- **Colours:** green is the core, teal is the sidecar, purple is a model, red dashed is a degraded result.
- **Lines:** a solid line is the path of every parse. A dashed line is optional or for evaluation runs only.
- **Names:** each component in the target architecture must exist in the repo. `tests/test_system_design_diagrams.py` holds the list.

## See also

- **Layers and pipeline:** [architecture.md](architecture.md).
- **Images and socket:** [container.md](container.md).
- **Error codes:** [errors.md](errors.md).
