---
description: "The design patterns of ocr-reader: the code, the decision record and the gate of each one."
tags: [design, docs]
timestamp: 2026-12-16T00:50:39Z
---

# Patterns

**Bottom line:** ocr-reader uses 15 named patterns. The table gives the code, the decision record and the gate of each pattern. Before you add or change a pattern, read its row. Then extend the pattern in the same place, and make sure that its gate passes.

## Quickstart

```bash
uv run pytest -q tests/test_patterns_doc.py   # each code cell and each link exists
make lint layers                              # the import contracts in pyproject.toml
```

| Field | Value |
|---|---|
| Input | `src/AGENTS.md`, `docs/architecture.md`, the architecture decision records in `docs/adr/` |
| Gate | `tests/test_patterns_doc.py::test_each_code_reference_of_the_patterns_doc_exists` |

## Pattern map

Each code cell has the form `path::name`. The gate in `make test all` fails when a path, a name or a link does not exist. Thus a rename in the code must also change this file.

| Pattern | Why | Code | Decision | Gate |
|---|---|---|---|---|
| Composition root | One module builds the service, so each interface gets the same readers, models and stores | `src/wiring.py::build_service`, `src/wiring.py::build_worker_service`, `src/wiring.py::ReaderConfig` | [ADR 0002](adr/0002-ports-and-adapters.md) | `make lint layers`, `src/adapters/models/tests/test_provider_client.py::test_build_service_shares_one_client_and_closes_it_once` |
| Ports and adapters | The core asks for a narrow Protocol, so a test gives a fake and a new adapter changes no rule | `src/application/ports/outbound.py::DocumentReader`, `src/application/ports/outbound.py::ArtifactStore`, `src/application/ports/outbound.py::RecipeStore`, `src/application/ports/fakes.py::FAKES`, `src/adapters/readers/registry.py::FileReader`, `tests/fakes.py::FakeProvider` | [ADR 0002](adr/0002-ports-and-adapters.md) | `make lint layers`, `src/application/ports/tests/test_port_rules.py::test_each_port_has_at_most_two_methods`, `src/application/ports/tests/test_port_rules.py::test_each_port_has_a_contract_test` |
| Interfaces use inbound ports | The cli, api, mcp, dashboard, worker, sidecar and sidecar client call the application only through `application.ports`, so a interface cannot reach a stage | `src/application/ports/inbound.py::PublicRunView`, `src/application/pipeline/surface_views.py::SurfaceViews`, `src/wiring.py::build_views` | [ADR 0002](adr/0002-ports-and-adapters.md) | `make lint layers` |
| Deterministic first | Bank exchange files never call a model, so the same file gives the same rows | `src/domain/statement/recipe/recipe.py::BANK_FILE_KINDS`, `src/adapters/readers/detect.py::sniff` | [ADR 0003](adr/0003-deterministic-first.md) | `tests/test_bank_file_report.py::test_mt940_unknown_iban_never_calls_model` |
| Recipes as data | The first file of a layout drafts a recipe once, and later files run it with no model | `src/domain/statement/recipe/recipe.py::Recipe`, `src/domain/statement/recipe/recipe.py::apply_recipe`, `src/adapters/recipes/__init__.py::FsRecipeStore` | [ADR 0001](adr/0001-model-and-architecture.md) | `src/adapters/recipes/tests/test_recipes.py::test_held_out_format_drafts_once_then_runs_without_a_model` |
| Model gate | One model call runs at a time, so the 32 GB machine keeps its memory budget. In process, `_ModelGate` is the gate. In the sidecar, the `Gateway` instance is the one gate, and the model ports get `NO_GATE` | `src/adapters/models/local.py::_ModelGate`, `src/adapters/models/local.py::configure_model_gate`, `src/ops/gateway/door.py::Gateway`, `src/adapters/models/local.py::NO_GATE` | [ADR 0001](adr/0001-model-and-architecture.md) | `src/adapters/models/tests/test_models.py::test_gate_serialises_model_calls`, `src/adapters/sidecar/tests/test_eval_route.py::test_a_sidecar_call_does_not_wait_on_the_in_process_gate` |
| Error codes | A failure becomes one typed error, so a bad file gives a failed result and no crash | `src/domain/kernel/errors/errors.py::OcrReaderError`, `src/domain/kernel/errors/errors.py::ERROR_SPECS`, `src/domain/kernel/errors/errors.py::classify` | [ADR 0005](adr/0005-output-contract-and-errors.md) | `src/application/ports/tests/test_inbound_ports.py::test_classify_turns_any_exception_into_a_typed_error` |
| Closed error codes | One enum holds each code, and each entry point maps each code once, so the report, the exit code and the HTTP status agree | `src/domain/kernel/errors/codes.py::Code`, `src/domain/kernel/errors/codes.py::FAULT_GROUPS`, `src/adapters/cli/exits.py::EXIT_CODES`, `src/adapters/api/status.py::HTTP_STATUS` | [ADR 0005](adr/0005-output-contract-and-errors.md), [ADR 0014](adr/0014-foundations-and-domain-groups.md) | `src/domain/kernel/errors/tests/test_codes.py::test_each_code_is_in_exactly_one_fault_group`, `src/adapters/cli/tests/test_exits.py::test_each_code_has_one_exit_code_row`, `src/adapters/api/tests/test_status.py::test_each_code_has_one_http_status_row` |
| Clock port | The core reads time only through a Protocol, so a test sets the time and a run gives the same report | `src/application/ports/clock.py::Clock`, `src/application/ports/fakes.py::FixedClock`, `src/wiring.py::SystemClock` | [ADR 0002](adr/0002-ports-and-adapters.md), [ADR 0014](adr/0014-foundations-and-domain-groups.md) | `tests/test_boundary_reads.py::test_the_core_gets_time_only_from_the_clock_port`, `src/application/ports/tests/test_clock.py::test_the_fixed_clock_moves_only_when_told` |
| Feature folders | Each folder holds its code, its agent guide, its open items and its tests, so the why sits next to the code | `devkit.toml`, `src/AGENTS.md` | [ADR 0013](adr/0013-feature-folders.md) | `make lint structure`, `tests/test_feature_folders.py::test_each_feature_folder_has_docs_and_tests` |
| Out-of-process reader | A host app reads a file through a pipe worker that loads no network library | `src/adapters/worker/serve.py::serve`, `src/adapters/worker/frames.py::read_request` | [ADR 0010](adr/0010-out-of-process-reader.md) | `src/adapters/worker/tests/test_worker.py::test_the_worker_loads_no_client_server_or_database_library` |
| Limits as tests | Each limit has one row and one test, so a doc value cannot drift from the code | `docs/limits.md`, `tests/test_limits_doc.py::test_row_names_a_real_test`, `tests/test_size_limits.py::test_every_module_is_within_the_size_limits` | [ADR 0007](adr/0007-quality-limits-as-tests.md) | `tests/test_limits_doc.py::test_row_value_matches_the_code` |
| No-model provider | A process with no model server still gets a page reader, so a scan fails with a code and no crash | `src/adapters/no_model/no_model.py::NoModelOCR` | [ADR 0010](adr/0010-out-of-process-reader.md) | `src/adapters/no_model/tests/test_no_model.py::test_a_scan_fails_cleanly_in_a_process_with_no_model_server` |
| Operations modules | Each module imports no app package, so a second process or another project can run it | `src/ops/gateway/door.py::Gateway`, `src/ops/frames/frames.py::read_frame`, `src/ops/secure/checks.py::check_socket`, `src/ops/observe/events.py` | [ADR 0015](adr/0015-sidecar-image-for-operations.md) | `make lint layers`, `tests/test_ops_rules.py::test_an_ops_module_imports_no_app_package_and_no_other_ops_module` |
| Sidecar model door | The core sends each model call over one socket to the sidecar, which holds the only route out, one try and the job deadline | `src/adapters/sidecar/handlers.py::ModelDoor`, `src/adapters/sidecar_client/link.py::SidecarLink`, `src/adapters/sidecar_client/clients.py::SidecarVisionOCR` | [ADR 0015](adr/0015-sidecar-image-for-operations.md) | `src/adapters/sidecar_client/tests/test_link.py::test_a_job_with_little_time_left_gives_timeout_inside_that_time`, `src/adapters/sidecar/tests/test_eval_route.py::test_the_sidecar_hashes_the_bytes_and_not_the_callers_digest` |

## Use and extend each pattern

- **Composition root:** add a new adapter to `build_service` only. A feature never imports `wiring` or `ocr_reader`.
- **Ports and adapters:** add a Protocol with 2 methods or fewer to `src/application/ports/inbound.py` or `src/application/ports/outbound.py`. Add its fake to `FAKES` in `src/application/ports/fakes.py`, and a `test_contract_*.py` that runs the same checks on the fake and on the adapter.
- **Interfaces use inbound ports:** a interface gets a new application function as a method of an inbound port. `wiring.py` gives the object. Only the worker imports `application.pipeline`.
- **Deterministic first:** a new bank exchange format gets a reader and a kind in `BANK_FILE_KINDS`. It never gets a model call.
- **Recipes as data:** add a built-in recipe file to `src/adapters/recipes/builtin/`. Never add parse code for one bank layout.
- **Model gate:** wrap each new model call in the gate. Keep `max_concurrent_model_calls` at 1.
- **Error codes:** add a subclass of `OcrReaderError` and its row in `ERROR_SPECS`. Then add its row to `docs/errors.md`.
- **Closed error codes:** add the code to `Code` and to one group in `FAULT_GROUPS`. Then add its row to `EXIT_CODES` and `HTTP_STATUS`. Never write a code string outside `src/domain/kernel/errors/`.
- **Clock port:** the core asks for a `Clock`. A test gives `FixedClock`, and `build_service` gives `SystemClock`. Never read the time in the core.
- **Feature folders:** a new folder gets `AGENTS.md`, `TODO.md` and `tests/`. Add a new root to `[structure] roots` in `devkit.toml`.
- **Out-of-process reader:** keep the worker free of `httpx` and of every server library. A new response field goes in `src/adapters/worker/frames.py`.
- **Limits as tests:** add a row to `docs/limits.md` that names its test. Never write the value only in the doc.
- **No-model provider:** a new process with no model server uses `NoModelOCR`. Never import `src/adapters/models/` there.
- **Operations modules:** a new module goes in `src/ops/` with its own `config.py`, `codes.py`, `ports.py`, `fakes.py` and `tests/`. It imports only the standard library.
- **Sidecar model door:** a new outbound call gets an op in `src/adapters/sidecar/wire.py`, a handler in `Handlers` and a client in `src/adapters/sidecar_client/clients.py`. A model call sends the job time left.
