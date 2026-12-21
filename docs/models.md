---
description: "Local model: when the one model runs, its settings and its prompts."
tags: [spec, docs]
timestamp: 2026-12-06T22:22:04Z
---

# Local Models: one model, `qwen3.5:latest`

Most bank files need no model. One local model, `qwen3.5:latest`, reads scans and photos, names unknown banks and drafts recipes.

Decision record: [ADR 0001](adr/0001-model-and-architecture.md). Configuration keys: [configuration.md](configuration.md).

## Quickstart

```bash
ollama pull qwen3.5:latest
uv run ocr-reader doctor
uv run ocr-reader recipes test
```

- **Dashboard:** the `Config` page shows the settings and checks the connection.
- **doctor:** checks the model server is local, reachable, has the model and runs it on this computer. It warns about a rejected build.
- **recipes test:** replays every recipe's regression sample with no model.
- **`make test model`:** runs the opt-in model tests in `tests/e2e/test_model_e2e.py` against the real local Ollama. It is slow. Add `ARGS=--record-cassettes` to save the model answers under `tests/cassettes/`.
- **Cassette provenance:** each recording writes `provenance.json` with the model, its digest, the prompt set hash and the date. The golden tests and the replay evaluation refuse a cassette whose prompt set hash differs from `prompt_set_hash()`. After a prompt change, run `make test golden`.

## When a Model Runs

| File | Model call | Time |
|---|---|
| CSV, TXT, Excel, ODS, HTML-XLS, CAMT.053, OFX, MT940 | None | Under 0.5 s |
| Digital PDF with a text layer | None; one re-read only if a page fails the balance or date check | Under 0.5 s |
| Scanned PDF, photo, image | Reads every page, then checks it in zoomed bands | About 66 s per page on an M4 Pro |
| New format with unknown column names (never a bank file) | Drafts a recipe, at most 2 revisions; later files run with no model once it is saved | Seconds to a minute |
| Unknown bank of such a format | Reads the masked header, at most 2 calls per file | Seconds |

- **Source:** the November 2026 image benchmark (see Measured Results).
- **M1 time:** about 50 to 300 s per page, see [limits.md](limits.md).

## Install

- **Apple Silicon:** `ollama pull qwen3.5:latest` can deliver the rejected nvfp4/mlx build.
- **Pull the pinned build:** `ollama pull qwen3.5:9b-q4_K_M`, then `ollama cp qwen3.5:9b-q4_K_M qwen3.5:latest`.
- **Check:** `ollama show qwen3.5:latest` must say `Q4_K_M`. Verified on Ollama 0.40.18.

## Default Model

| Item | Value |
|---|---|
| Model | `qwen3.5:latest` (9B, GGUF Q4_K_M, Ollama) |
| Config key | `model` |
| Context | `num_ctx = 8192` |
| Memory | 5.8 GB at 8192, 6.1 GB at 16384 |
| Output | `temperature 0`, `think: false`, JSON for bank and column tasks |
| Roles | Vision, bank detection, column mapping, recipe drafting |

- **No fallback model:** the same model re-reads a failed page once at `retry_dpi = 300`. Then the service flags the page `needs_review`.
- **Gates:** every model output passes the same gates as a rules-only result. See [architecture](architecture.md).

## M1 32 GB Memory Guidelines

- **GPU budget:** the M1 32 GB gives the GPU about 21 GB. The model needs 5.8 GB.
- **`num_ctx`:** keep 8192. Raising it to 16384 adds 0.3 GB.
- **`keep_alive`:** keep `"5m"`. Ollama unloads the model 5 minutes after the last call.
- **`max_concurrent_model_calls`:** keep 1. In process, the class `_ModelGate` in `src/adapters/models/local.py` lets that many model calls run at once. In the sidecar, the `Gateway` of `ops.gateway` is the one gate, and the model ports skip `_ModelGate` (`NO_GATE`).
- **Waiting calls:** a second request from the API or MCP waits at the gate. It never loads the model a second time. A cancelled or expired job leaves the gate within 0.5 s.
- **Sent calls:** the read timeout is the provider limit or the time left of `timeout_s`, whichever is shorter. A cancel closes a sent call.
- **Guardrail:** a candidate model must stay at or below 18 GB at `num_ctx` 8192. This leaves headroom under the 21 GB limit.

## Measured Results

All numbers come from one benchmark. Machine: MacBook Pro **M4 Pro, 48 GB**, not the M1. Ollama 0.40.18.

- **Test documents:** 13 image documents, 114 pages. Five 465-row statements, three scan resolutions, five degraded scans.
- **Silent error:** a wrong amount or balance that the balance check did not flag. The limit is 0.
- **Source:** the November 2026 image benchmark. The repo does not keep its scripts and raw notes.

| Metric | `qwen3.5:latest` | `qwen3.5:9b-nvfp4` | `qwen3.5:9b-mlx` | `gemma4:26b` |
|---|---:|---:|---:|---:|
| Key fields straight-through | 12/13 | 9/13 | 9/13 | 4/13 |
| Silent errors | 0 | 0 | 1 | 3 |
| Cell accuracy | 99.57% | 99.11% | 98.93% | 98.81% |
| Seconds per page | 66.5 | 60.4 | 64.1 | 24.7 |
| Guardrails | Pass | Fail (truncation) | Fail (silent error) | Fail (silent errors, not 9B) |

- **Key fields straight-through:** every row found, none invented, every date, amount and balance exact.
- **Same output on repeat runs:** 5/5, 2/5, 4/5 and 1/5.
- **Known limit:** Å/Ä/Ö are 97.76% correct. No gate can catch a text error ([ADR 0001](adr/0001-model-and-architecture.md)).

Five degraded scans only, same models and order:

| Metric | `qwen3.5:latest` | `qwen3.5:9b-nvfp4` | `qwen3.5:9b-mlx` | `gemma4:26b` |
|---|---:|---:|---:|---:|
| Cell accuracy | 99.6% | 95.2% | 98.3% | 91.2% |
| Phone-photo cells | 97.8% | 97.2% | 93.3% | 63.9% |
| Rows found / invented | 100% / 0 | 100% / 0 | 100% / 1 | 98.67% / 0 |

Model load memory, not tied to the scans:

| Metric | `qwen3.5:latest` | `qwen3.5:9b-nvfp4` | `qwen3.5:9b-mlx` | `gemma4:26b` |
|---|---:|---:|---:|---:|
| Memory at `num_ctx` 8192 | 5.8 GB | 7.7 GB | 9.3 GB | 17.1 GB |

## Why Not Other Models

| Model | Reason |
|---|---|
| `gemma4:26b` (MLX) | 4/13 straight-through, 3 silent errors, 63.9% of cells on a phone photo, 1/5 identical repeats, 17.1 GB at 8192, cut-off JSON for bank detection |
| `gemma4:26b-a4b-it-q4_K_M` (llama.cpp) | 0/12 straight-through, 70.01% of cells, 30 silent errors, damaged output, a repeatable server crash |
| `qwen3.5:9b-nvfp4`, `qwen3.5:9b-mlx` | 4-10% faster but less stable: 2/5 and 4/5 identical repeats; one truncated page; one silent error |
| `glm-ocr` | 0% on every layout: plain text lines, no table columns |
| `deepseek-ocr` | 24.2% overall; broken HTML tables and leaked markers through Ollama |

- **gemma llama.cpp strength:** it gave 7/7 usable bank-detection answers, against 6/7 for qwen. A second 18 GB model is not worth it.
- **glm-ocr plus code:** about 3x faster on known PDF layouts. Å/Ä/Ö drop to 85-90%. Each bank layout needs its own parser.
- **Re-test triggers:** three cases. A new Ollama release fixes MLX reliability. A better 9B image model appears. Real statements show a gap ([ADR 0001](adr/0001-model-and-architecture.md)).

## Routes

The route list is `docs/compliance/models.yaml`. `tests/model_list.py` checks it. The kit `devkit_regcheck` reads it for AIA-05 and GDPR-06.

| Route | Use | Host | Key variable | Files |
|---|---|---|---|---|
| `ollama` | `app` | `127.0.0.1` | none | All files |
| `openrouter` | `eval` | OpenRouter | `ROUTER_API_KEY` | Synthetic files only |

- **App route:** each `use: app` route is on a loopback host. Its one model is `DEFAULT_MODEL` in `application.ports.settings`. The primary model of each role is that model.
- **Evaluation route:** a `use: eval` route gives the name of its key variable in `key_env` and holds no key. Its `provider` sets `zdr: true` and `data_collection: deny`.
- **Evaluation use only:** evaluation runs and development work use the evaluation route on synthetic files. The app never uses it. ADR 0004 and rule 2 stay true for the app and for each real file.
- **Evaluation models:** three vision models with open weights are candidates to compare in evaluation runs. A value that starts with `verify:` is not confirmed from the card of the maker.
- **Digest and price:** each model has a `digest` and a `price`. The `digest` is `null` until an evaluation run records the build that it measured.
- **Digest check:** before each model call, `DigestGuard` (`src/adapters/models/digest.py`) reads the digest of the model from the Ollama tags list. It compares it with the `digest` of the `ollama` route model with the same `id`. If they are different, or the record is `null`, the call stops with `model_not_evaluated` and the model is not called. `ocr-reader doctor` does the same check. A replay or no-model run does not do the check.
- **Record a digest:** after a real evaluation run, copy the full digest from the `Model digest` line of `eval/compare/<model>/RESULTS.md` into `digest` of the model in `docs/compliance/models.yaml`. A new `ollama pull` of the same tag can change the build: then run the evaluation again before you record the new digest.
- **Digest source:** `wiring.py` gives the record to the check from the `model_digests` configuration key. When the key is not set, `load_digests` reads `docs/compliance/models.yaml`. A container image has no `docs/` folder: set `model_digests` in its configuration file.
- **Synthetic inputs:** `tests/corpus/MANIFEST.json` and `tests/synthetic_digests.json` hold the SHA-256 of each synthetic file. `tests/test_synthetic_digests.py` checks them.
- **Route check:** `build_sidecar` loads the evaluation routes and the two digest lists from `src/adapters/sidecar/routes.py`. The gateway opens the route only on the `eval` profile, for its `https` host and a listed input SHA-256. Else the call gets `model_route_refused`. A missing key gives `model_key_missing`. There is no default key.
- **Client:** `RouterProvider` (`src/adapters/models/router.py`) sends the same chat body as `OpenAICompatProvider`, with the `provider` rules of the route. It makes one try for each call.

### Run an evaluation on OpenRouter

Use only the synthetic files of `eval/cases.yaml`. A real file gets `model_route_refused`.

1. Set `ROUTER_API_KEY` in the environment. You can set `ROUTER_BASE_URL` to change the URL of the route. Its host must stay the host in `docs/compliance/models.yaml`.
2. Run `make eval run MODEL=openrouter/gemma-3-27b RUNS=1`. The name is a key of `models` in `docs/compliance/models.yaml`.
3. `eval/evaltask/routed.py` starts `python -m adapters.sidecar` with `profile = "eval"` on a temporary socket. The core process keeps its offline guard and sends each model call to that sidecar.
4. Without a key, each model case stops with `model_key_missing`, and no call leaves this computer.

## See also

- **Decision:** [ADR 0001](adr/0001-model-and-architecture.md) explains why there is one model.
- **Security:** [security](security.md) says the model server must run on this machine.
- **CLI:** [cli](cli.md) lists the `doctor` and `recipes` options.
