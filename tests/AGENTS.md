---
description: "Test suite rules: offline tests, quality gates, fixtures and the tests of several features."
tags: [agents, tests]
timestamp: 2026-12-06T22:22:02Z
---

# AGENTS.md: Test Suite (`tests/`)

Offline tests and quality gates. Rules in [ADR 0007](../docs/adr/0007-quality-limits-as-tests.md) and [ADR 0008](../docs/adr/0008-test-data-and-evidence.md).

## Rules
- **Where tests sit:** a test of one feature sits in `src/<layer>/<feature>/tests/` ([ADR 0013](../docs/adr/0013-feature-folders.md)). Tests of several features and end to end sit here.
- **Fakes over mocks:** use `FakeProvider` (`tests/fakes.py`, fixtures in the root `conftest.py`), `MemoryArtifactStore` (`adapters/store/memory.py`), `ReplayOCR` and `ReplayLanguageModel` (`adapters/models/replay.py`). Do not patch private methods.
- **No live model:** the default run uses `-m "not model"` and needs no Ollama. The real-model tests sit in `tests/e2e/`, and `make test model` runs them.
- **Gate tests (keep them passing):**
  - `test_architecture.py`: import rules, no domain I/O, no cross-interface imports. `make lint layers` holds the import contracts in `pyproject.toml`.
  - `src/domain/kernel/report/tests/test_contract.py`: schema `3.1` against `tests/snapshots/`.
  - `test_security.py`: formula injection, loopback hosts, server allowlist, XML defusing.
  - `src/adapters/readers/tests/test_readers.py`: ZIP entry, ratio and size limits.
  - `src/adapters/models/tests/test_tables.py`: `find_tables` drops hidden HTML.
  - `test_interface_parity.py`: library, CLI, API and MCP return the same report for the parity fixtures.
  - `test_size_limits.py`: 350 lines per module and complexity 10, through the kit lint `lint_size`.
  - `test_model_list.py`: the routes in `docs/compliance/models.yaml`. A `use: app` route is loopback and runs `DEFAULT_MODEL`. A `use: eval` route names `key_env` and sets `zdr: true` and `data_collection: deny`.
  - `test_synthetic_digests.py`: the SHA-256 of each corpus, cassette and sample file. After you change one of these files, run `uv run python -m tests.synthetic_digests`.
  - `test_docs_style.py`: every Markdown file passes the STE check at `[lints] ste_level`, with the glossary terms.
  - **Path traversal:** `src/adapters/api/tests/test_api.py` (upload name `"../../etc/"`), `src/application/ports/tests/test_inbound_ports.py` (`get_job_rows("../../etc")`), `src/adapters/recipes/tests/test_recipes.py` (recipe id `"../../etc"`), `test_interface_parity.py::test_mcp_refuses_a_path_outside_the_allowed_roots`.
- **Clocks:** mark a wall-clock budget `timing`. `make test all` runs those alone, without coverage.
- **Coverage:** `make test all` runs `test cov`. It fails under 90% for `domain` and `application` (`CORE_COV_MIN`). It fails under 92% for `adapters`, `security.py`, `wiring.py` and `ocr_reader.py` (`ADAPTER_COV_MIN`). Both values are in the `Makefile`. A bare `pytest --cov` reports but does not gate.
- **Schema change:** review the diff, then bump `SCHEMA_VERSION` (breaking) or rerun with `UPDATE_SNAPSHOTS=1`.
- **Corpus limit:** `tests/corpus/` stays at or under 6 MiB (`test_corpus.py`).
- **Lint exceptions:** each per-file `ruff` exception in `pyproject.toml` and each `# noqa` names a rule only. The reason goes to the `AGENTS.md` of the folder (`test_no_free_text.py`).
- **Synthetic data only:** never add a real statement to tests or fixtures. Git tracks the test PDFs in `tests/pdf/` and `tests/corpus/`.
