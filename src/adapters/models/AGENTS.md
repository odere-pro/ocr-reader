---
description: "Models: the one local model client, its prompts, its gate and the cassette replay for tests."
tags: [agents, models]
timestamp: 2026-12-12T12:00:00Z
---

# models

**Bottom line:** the model client. It sends a call only to a local host. It sends one call at a time, with a pinned model and a fixed prompt.

## Why

The model runs on the same laptop. One gate keeps the M1 budget, and the host list keeps the data local ([ADR 0004](../../../docs/adr/0004-local-only-security.md)).

## How

| File | What it holds |
|---|---|
| `http.py` | The `httpx` client, the host list and the timeouts |
| `local.py` | `_ModelGate`, the server check and the PII refusal of text calls |
| `ollama.py, openai_compat.py` | The two providers |
| `router.py` | `RouterProvider`: the `https` client of the evaluation route. Only the sidecar builds it, on the `eval` profile. An empty key raises `ConfigurationError` |
| `prompts.py` | The prompts of each page kind |
| `abortable.py` | A transport that stops on cancel or deadline |
| `check.py` | `check_model` for `ocr-reader doctor` |
| `digest.py` | `DigestGuard`: no model call for a build without an eval record of its digest |
| `replay.py` | Cassette record and replay for tests; `require_current` refuses a cassette from another prompt set |

- **Client:** keep `trust_env=False` and `follow_redirects=False` on the `httpx.Client` (`http.py`).
- **Gate:** in process, gate calls with `_ModelGate` (`local.py`), limit `max_concurrent_model_calls = 1`. A waiting call stops on cancel or deadline (`application/runs/job_scope.py`). In the sidecar, `build_sidecar` gives each model port `NO_GATE`, and the `Gateway` instance of `ops.gateway` is the one gate.
- **One try:** `HttpProvider._send` sends a call one time. A `502`, `503` or `504` answer, a refused connection or a refused `think` gives the stable code of that failure. There is no retry, no backoff and no second call without `think`. `tests/test_ops_rules.py` scans this folder for retry, backoff and sleep names.
- **Prompts:** keep separate prompts for `VISION_SCAN`, `PHOTO`, `DIGITAL_HYBRID` and `BALANCE_REPAIR` (`prompts.py`).
- **PII refusal:** `LocalLanguageModel.complete_json` calls `find_pii` (`application/model_calls/untrusted.py`) on the system and user prompt. On a match it raises `PiiRefusedError`, a `ModelCallFailed`, before the gate and the model. This is regcheck GDPR-03.
- **Vision path:** `LocalVisionOCR` does not refuse PII. The page image holds the whole statement, and a text check cannot see it. Code does not mask the digital-hybrid text layer or the repair hints, so the model can confirm digits. The owner chose this scope ([TODO.md](TODO.md)).
- **Hosts:** a model URL must be on `allowed_model_hosts`: `127.0.0.1`, `::1` or `localhost`. The one exception is `RouterProvider`. The sidecar gateway checks its host, its profile and the input SHA-256 before each call ([docs/models.md](../../../docs/models.md)).
- **Run:** `uv run pytest src/adapters/models`: runs the tests of this folder.
- **Tests:** `src/adapters/models/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
