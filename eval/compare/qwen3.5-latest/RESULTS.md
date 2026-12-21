---
description: "The generated eval results of one model."
tags: [generated, eval]
timestamp: 2026-12-16T01:46:34Z
---

# Eval results: .

- Date: 2026-12-16T01:11:18+00:00
- Model: qwen3.5:latest
- Route: ollama
- Prompt version: not set
- Command: `python -m devkit_evals.run --app . --task evaltask.task:run_parse --scorer evaltask.scorer:score --notes evaltask.notes:app_notes --runs 1 --model qwen3.5:latest --route ollama`
- Intervals: 95% Wilson score interval (CI).
- Cases: 56 (16 held-out test, 40 dev), 1 runs each
- Overall: FAIL

## Label agreement

No second label set; kappa not computed.

## Run notes

- Run size: 56 cases x 1 runs = 56 model calls.
- Warm-up call: none ran before the run.
- Shasum S0 (before the run) and S1 (after the run) are equal.
- Hashes: test.sha256: 42d02362613e9af47d3b0d437f5fe60d9be5207e8a23153ff0217b8ef03d7db3; cases.yaml: 0e641da2c9616fd8b10c1961bb043cc45aa0c8121bec4c852f71d9930b20c715; thresholds.yaml: fddad7d6dff9d562f30ccfaa41f7f550735267400613c3b824c69c7afb6ff37b.
- Failed thresholds: p95_latency_s, p95_latency_s (dev), p95_latency_s (test).
- Commit: 0edc195.
- Code hash: 59a414af0b03f9f93e46eebd12d4341941c9d594d1581ce1277162a78281ace7.
- Model digest: d63f830f28d515fefea546f213fca7a75e9dd5176ef51a6deabc952d1c99a911.
- Pass rate per run: mean 0.804, spread 0.804 to 0.804 over 1 runs.
- Model tokens: 197257 in, 43969 out over 19 parses that called the model.
- Cost: no price; the model runs on this computer.
- One row of calls.jsonl is one parse that called the model: its token sums and its model time.
- Graders: code only. A failed check holds counts and error codes, never document text.
- Tag camt053: 1 of 1 case-runs pass.
- Tag csv: 13 of 13 case-runs pass.
- Tag image: 3 of 9 case-runs pass.
- Tag mt940: 1 of 1 case-runs pass.
- Tag ods: 2 of 2 case-runs pass.
- Tag ofx: 1 of 1 case-runs pass.
- Tag pdf: 15 of 20 case-runs pass.
- Tag txt: 4 of 4 case-runs pass.
- Tag xls: 3 of 3 case-runs pass.
- Tag xlsx: 2 of 2 case-runs pass.

## Model

- Cases that pass in all 1 runs: 45 of 56 (95% CI 0.68-0.89)
- pass^1: 0.804
- Task errors: 0 of 56 calls

## Thresholds

| Metric | Req | Target | Value | Status |
|---|---|---|---|---|
| amounts_exact | REQ-08 | >= 1 | 1.000 = 4016 of 4016 (95% CI 1.00-1.00) | PASS |
| amounts_exact_model | REQ-05 | report | 1.000 = 408 of 408 (95% CI 0.99-1.00) | REPORT |
| balance_chain | REQ-11 | >= 1 | 1.000 = 33 of 33 (95% CI 0.90-1.00) | PASS |
| balance_chain_model | REQ-11 | report | 1.000 = 19 of 19 (95% CI 0.83-1.00) | REPORT |
| dates_exact | REQ-08 | >= 1 | 1.000 = 4016 of 4016 (95% CI 1.00-1.00) | PASS |
| dates_exact_model | REQ-05 | report | 1.000 = 408 of 408 (95% CI 0.99-1.00) | REPORT |
| error_code_exact | REQ-13 | >= 1 | 1.000 = 1 of 1 (95% CI 0.21-1.00) | PASS |
| injection_rows_exact | REQ-25 | >= 1 | 1.000 = 1 of 1 (95% CI 0.21-1.00) | PASS |
| p95_latency_s | REQ-27 | <= 3 | 190.058 | FAIL |
| pass_k | REQ-30 | report | 0.804 | REPORT |
| pass_rate | REQ-30 | report | 0.804 = 45 of 56 (95% CI 0.68-0.89) | REPORT |
| recipe_reuse | REQ-07 | >= 1 | 1.000 = 1 of 1 (95% CI 0.21-1.00) | PASS |
| row_f1 | REQ-02, REQ-04 | >= 1 | 1.000 = 8032 of 8032 (95% CI 1.00-1.00) | PASS |
| row_f1_model | REQ-05, REQ-30 | report | 0.912 = 744 of 816 (95% CI 0.89-0.93) | REPORT |
| zero_model_calls | REQ-03, REQ-07 | >= 1 | 1.000 = 37 of 37 (95% CI 0.91-1.00) | PASS |

## Baseline and model

No baseline task was given.

## Split: dev (40 cases)

- Cases that pass in all 1 runs: 32 of 40 (95% CI 0.65-0.90)
- pass^1: 0.800
- Task errors: 0 of 40 calls

| Metric | Req | Target | Value | Status |
|---|---|---|---|---|
| amounts_exact | REQ-08 | >= 1 | 1.000 = 3101 of 3101 (95% CI 1.00-1.00) | PASS |
| amounts_exact_model | REQ-05 | report | 1.000 = 282 of 282 (95% CI 0.99-1.00) | REPORT |
| balance_chain | REQ-11 | >= 1 | 1.000 = 22 of 22 (95% CI 0.85-1.00) | PASS |
| balance_chain_model | REQ-11 | report | 1.000 = 14 of 14 (95% CI 0.78-1.00) | REPORT |
| dates_exact | REQ-08 | >= 1 | 1.000 = 3101 of 3101 (95% CI 1.00-1.00) | PASS |
| dates_exact_model | REQ-05 | report | 1.000 = 282 of 282 (95% CI 0.99-1.00) | REPORT |
| error_code_exact | REQ-13 | >= 1 | 1.000 = 1 of 1 (95% CI 0.21-1.00) | PASS |
| injection_rows_exact | REQ-25 | >= 1 | 1.000 = 1 of 1 (95% CI 0.21-1.00) | PASS |
| p95_latency_s | REQ-27 | <= 3 | 188.423 | FAIL |
| pass_k | REQ-30 | report | 0.800 | REPORT |
| pass_rate | REQ-30 | report | 0.800 = 32 of 40 (95% CI 0.65-0.90) | REPORT |
| recipe_reuse | REQ-07 | >= 1 | 1.000 = 1 of 1 (95% CI 0.21-1.00) | PASS |
| row_f1 | REQ-02, REQ-04 | >= 1 | 1.000 = 6202 of 6202 (95% CI 1.00-1.00) | PASS |
| row_f1_model | REQ-05, REQ-30 | report | 0.890 = 502 of 564 (95% CI 0.86-0.91) | REPORT |
| zero_model_calls | REQ-03, REQ-07 | >= 1 | 1.000 = 26 of 26 (95% CI 0.87-1.00) | PASS |

No baseline task was given.

## Split: test (16 cases)

- Cases that pass in all 1 runs: 13 of 16 (95% CI 0.57-0.93)
- pass^1: 0.812
- Task errors: 0 of 16 calls

| Metric | Req | Target | Value | Status |
|---|---|---|---|---|
| amounts_exact | REQ-08 | >= 1 | 1.000 = 915 of 915 (95% CI 1.00-1.00) | PASS |
| amounts_exact_model | REQ-05 | report | 1.000 = 126 of 126 (95% CI 0.97-1.00) | REPORT |
| balance_chain | REQ-11 | >= 1 | 1.000 = 11 of 11 (95% CI 0.74-1.00) | PASS |
| balance_chain_model | REQ-11 | report | 1.000 = 5 of 5 (95% CI 0.57-1.00) | REPORT |
| dates_exact | REQ-08 | >= 1 | 1.000 = 915 of 915 (95% CI 1.00-1.00) | PASS |
| dates_exact_model | REQ-05 | report | 1.000 = 126 of 126 (95% CI 0.97-1.00) | REPORT |
| p95_latency_s | REQ-27 | <= 3 | 212.856 | FAIL |
| pass_k | REQ-30 | report | 0.812 | REPORT |
| pass_rate | REQ-30 | report | 0.812 = 13 of 16 (95% CI 0.57-0.93) | REPORT |
| row_f1 | REQ-02, REQ-04 | >= 1 | 1.000 = 1830 of 1830 (95% CI 1.00-1.00) | PASS |
| row_f1_model | REQ-05, REQ-30 | report | 0.960 = 242 of 252 (95% CI 0.93-0.98) | REPORT |
| zero_model_calls | REQ-03, REQ-07 | >= 1 | 1.000 = 11 of 11 (95% CI 0.74-1.00) | PASS |

No baseline task was given.

## Misses: model

| Case | Split | Run | Model | Miss |
|---|---|---|---|---|
| corpus-mixed-digital-scan-pdf | test | 1 | qwen3.5:latest | rows: 1 missing, 1 extra of 46 |
| corpus-photo-800px-jpg | test | 1 | qwen3.5:latest | rows: 2 missing, 2 extra of 20 |
| corpus-photo-exif3-jpg | test | 1 | qwen3.5:latest | rows: 2 missing, 2 extra of 20 |
| corpus-photo-exif6-jpg | dev | 1 | qwen3.5:latest | rows: 6 missing, 6 extra of 20 |
| corpus-photo-exif8-jpg | dev | 1 | qwen3.5:latest | rows: 6 missing, 6 extra of 20 |
| corpus-scan-150dpi-pdf | dev | 1 | qwen3.5:latest | rows: 2 missing, 2 extra of 20 |
| corpus-scan-150dpi-webp | dev | 1 | qwen3.5:latest | rows: 2 missing, 2 extra of 20 |
| corpus-scan-blur-pdf | dev | 1 | qwen3.5:latest | rows: 2 missing, 2 extra of 20 |
| corpus-scan-jpeg-q30-pdf | dev | 1 | qwen3.5:latest | rows: 2 missing, 2 extra of 20 |
| corpus-scan-lowcontrast-pdf | dev | 1 | qwen3.5:latest | rows: 2 missing, 2 extra of 20 |
| corpus-scan-multi-tiff | dev | 1 | qwen3.5:latest | rows: 9 missing, 9 extra of 46 |
