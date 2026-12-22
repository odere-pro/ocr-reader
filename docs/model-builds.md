---
description: "Which build of the local model the app uses, and the evals and benchmark behind the choice."
tags: [spec, docs]
timestamp: 2026-12-22T10:00:00Z
---

# Model Builds: the evaluation behind the installed model

The M1 evaluation run chose the nvfp4 quantization of `qwen3.5:9b`. `docs/compliance/models.yaml` records its digest. Install steps and settings: [models.md](models.md).

## M1 Evaluation

The 5-run evaluation of `eval/cases.yaml` on the **M1 32 GB** chose the nvfp4 build. The Q4_K_M build was slower and failed more scans. Both runs used Ollama 0.40.25 in December 2026; `eval/RESULTS.md` holds the full nvfp4 result. `eval/compare/qwen3.5-9b-q4-K-M/RESULTS.md` holds the full Q4_K_M result.

| Result | nvfp4 (`d63f830f`) | Q4_K_M (`56671c2a`) |
|---|---:|---:|
| Held-out test cases passing all 5 runs | 18/18 | 18/18 |
| Silent-error-free | 1.000 | 1.000 |
| All cases passing all 5 runs | 56/69 (pass^5 0.812) | 53/69 (pass^5 0.768) |
| Model-read cases exact in all runs | 21/34 | 18/34 |
| Scan and photo cases at 0 of 5 runs | 4 | 10 |
| p95 parse time with a model call | 207 s | 450 s |
| Same result in all 5 runs | 67/69 | 69/69 |
| Review precision | 0.37 | 0.50 |

- **Runner:** nvfp4 runs on the MLX runner, Q4_K_M on llama.cpp. On the M1 this makes Q4_K_M about 2.5 times slower.
- **Against the benchmark:** the M4 Pro benchmark (see Measured Results) chose Q4_K_M for stable repeats. The M1 evaluation confirms the stable repeats, but nvfp4 reads more scans and pages faster.

## Measured Results

All numbers come from one benchmark. Machine: MacBook Pro **M4 Pro, 48 GB**, not the M1. Ollama 0.40.18.

- **Test documents:** 13 image documents, 114 pages. Five 465-row statements, three scan resolutions, five degraded scans.
- **Silent error:** a wrong amount or balance that the balance check did not flag. The limit is 0.
- **Source:** the November 2026 image benchmark. The repo does not keep its scripts and raw notes.

| Result | `qwen3.5:latest` | `qwen3.5:9b-nvfp4` | `qwen3.5:9b-mlx` | `gemma4:26b` |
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

| Result | `qwen3.5:latest` | `qwen3.5:9b-nvfp4` | `qwen3.5:9b-mlx` | `gemma4:26b` |
|---|---:|---:|---:|---:|
| Cell accuracy | 99.6% | 95.2% | 98.3% | 91.2% |
| Phone-photo cells | 97.8% | 97.2% | 93.3% | 63.9% |
| Rows found / invented | 100% / 0 | 100% / 0 | 100% / 1 | 98.67% / 0 |

Model load memory, not tied to the scans:

| Result | `qwen3.5:latest` | `qwen3.5:9b-nvfp4` | `qwen3.5:9b-mlx` | `gemma4:26b` |
|---|---:|---:|---:|---:|
| Memory at `num_ctx` 8192 | 5.8 GB | 7.7 GB | 9.3 GB | 17.1 GB |

## Why Not Other Models

| Model | Reason |
|---|---|
| `gemma4:26b` (MLX) | 4/13 straight-through, 3 silent errors, 63.9% of cells on a phone photo, 1/5 identical repeats, 17.1 GB at 8192, cut-off JSON for bank detection |
| `gemma4:26b-a4b-it-q4_K_M` (llama.cpp) | 0/12 straight-through, 70.01% of cells, 30 silent errors, damaged output, a repeatable server crash |
| `qwen3.5:9b-mlx` | 4/5 identical repeats and one silent error in the M4 Pro benchmark |
| `glm-ocr` | 0% on every layout: plain text lines, no table columns |
| `deepseek-ocr` | 24.2% overall; broken HTML tables and leaked markers through Ollama |

- **gemma llama.cpp strength:** it gave 7/7 usable bank-detection answers, against 6/7 for qwen. A second 18 GB model is not worth it.
- **glm-ocr plus code:** about 3x faster on known PDF layouts. Å/Ä/Ö drop to 85-90%. Each bank layout needs its own parser.
- **Re-test triggers:** three cases. A new Ollama release fixes MLX reliability. A better 9B image model appears. Real statements show a gap ([ADR 0001](adr/0001-model-and-architecture.md)).
