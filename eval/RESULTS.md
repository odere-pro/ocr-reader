---
description: "The generated results of the last eval run."
tags: [generated, eval]
timestamp: 2026-12-16T12:00:00Z
---

# Eval results: .

- Date: 2026-12-21T11:17:55+00:00
- Model: replay
- Route: replay
- Prompt version: not set
- Command: `python -m devkit_evals.run --app . --task evaltask.task:run_parse --scorer evaltask.scorer:score --notes evaltask.notes:app_notes --runs 1 --model replay --route replay`
- Intervals: 95% Wilson score interval (CI).
- Cases: 64 (19 held-out test, 45 dev), 1 run each: 1 run, not a result
- Overall: PASS

## Label agreement

No second label set; kappa not computed.

## Run notes

- Run size: 64 cases x 1 runs = 64 model calls.
- Warm-up call: none ran before the run.
- Shasum S0 (before the run) and S1 (after the run) are equal.
- Hashes: test.sha256: f3be42cc14677921c93c7ba9723771d4d85caac30c851a600a64aed1477f1fb4; cases.yaml: 052c99bc8c21d762cbe7b4916728aafdb6f98885d0b753bbd532f4d59638a0c1; thresholds.yaml: 916cd51ddb3b979078d52a2b34accafd894acdafee62f7772be3a9ab5b1eed84.
- Failed thresholds: none.
- Commit: 3d9b807.
- Code hash: fb17a5ce2d7fd9db2a1317c95b51c70756a9d8d86b97ed7466e493b09d1b0365.
- Model digest: replay.
- Pass rate per run: mean 0.859, spread 0.859 to 0.859 over 1 runs.
- Runs: 1 run, not a result. Run RUNS=5 for pass^k and the flips.
- Case level row_f1: 40 of 40 cases exact in all runs (95% CI 0.91-1.00).
- Case level row_f1_model: 10 of 19 cases exact in all runs (95% CI 0.32-0.73).
- Case corpus-mixed-digital-scan-pdf: 0 of 1 runs pass (95% CI 0.00-0.79).
- Case corpus-photo-800px-jpg: 0 of 1 runs pass (95% CI 0.00-0.79).
- Case corpus-photo-exif3-jpg: 0 of 1 runs pass (95% CI 0.00-0.79).
- Case corpus-photo-exif6-jpg: 0 of 1 runs pass (95% CI 0.00-0.79).
- Case corpus-photo-exif8-jpg: 0 of 1 runs pass (95% CI 0.00-0.79).
- Case corpus-scan-300dpi-pdf: 0 of 1 runs pass (95% CI 0.00-0.79).
- Case corpus-scan-blur-pdf: 0 of 1 runs pass (95% CI 0.00-0.79).
- Case corpus-scan-lowcontrast-pdf: 0 of 1 runs pass (95% CI 0.00-0.79).
- Case corpus-scan-multi-tiff: 0 of 1 runs pass (95% CI 0.00-0.79).
- Model tokens: 0 in, 0 out over 19 parses that called the model.
- Cost: no price; the model runs on this computer.
- One row of calls.jsonl is one parse that called the model: its token sums and its model time.
- Graders: code only. A failed check holds counts and error codes, never document text.
- Tag camt053: 3 of 3 case-runs pass.
- Tag csv: 15 of 15 case-runs pass.
- Tag image: 5 of 10 case-runs pass.
- Tag mt940: 2 of 2 case-runs pass.
- Tag ods: 2 of 2 case-runs pass.
- Tag ofx: 2 of 2 case-runs pass.
- Tag pdf: 17 of 21 case-runs pass.
- Tag txt: 4 of 4 case-runs pass.
- Tag xls: 3 of 3 case-runs pass.
- Tag xlsx: 2 of 2 case-runs pass.

## Model

- Cases that pass in all 1 runs: 55 of 64 (95% CI 0.75-0.92)
- pass^1: 1 run, not a result
- Task errors: 0 of 64 calls

## Thresholds

| Metric | Req | Target | Value | Status |
|---|---|---|---|---|
| amounts_exact | REQ-08 | >= 1 | 1.000 = 4048 of 4048 (95% CI 1.00-1.00) | PASS |
| amounts_exact_model | REQ-05 | report | 0.995 = 406 of 408 (95% CI 0.98-1.00) | REPORT |
| balance_chain | REQ-11 | >= 1 | 1.000 = 33 of 33 (95% CI 0.90-1.00) | PASS |
| balance_chain_model | REQ-11 | report | 0.895 = 17 of 19 (95% CI 0.69-0.97) | REPORT |
| balance_exact | REQ-11 | >= 1 | 1.000 = 4048 of 4048 (95% CI 1.00-1.00) | PASS |
| balance_exact_model | REQ-11 | report | 1.000 = 408 of 408 (95% CI 0.99-1.00) | REPORT |
| booking_date_exact | REQ-08 | >= 1 | 1.000 = 4048 of 4048 (95% CI 1.00-1.00) | PASS |
| booking_date_exact_model | REQ-05 | report | 1.000 = 408 of 408 (95% CI 0.99-1.00) | REPORT |
| description_exact | REQ-08 | >= 1 | 1.000 = 4048 of 4048 (95% CI 1.00-1.00) | PASS |
| description_exact_model | REQ-05 | report | 0.953 = 389 of 408 (95% CI 0.93-0.97) | REPORT |
| error_code_exact | REQ-13 | >= 1 | 1.000 = 5 of 5 (95% CI 0.57-1.00) | PASS |
| injection_rows_exact | REQ-25 | >= 1 | 1.000 = 1 of 1 (95% CI 0.21-1.00) | PASS |
| p95_latency_s | REQ-27 | <= 3 | 1.307 | PASS |
| pass_k | REQ-30 | report | 1 run, not a result | REPORT |
| pass_rate | REQ-30 | report | 0.859 = 55 of 64 (95% CI 0.75-0.92) | REPORT |
| recipe_reuse | REQ-07 | >= 1 | 1.000 = 1 of 1 (95% CI 0.21-1.00) | PASS |
| reference_exact | REQ-08 | >= 1 | 1.000 = 3274 of 3274 (95% CI 1.00-1.00) | PASS |
| reference_exact_model | REQ-05 | report | 1.000 = 408 of 408 (95% CI 0.99-1.00) | REPORT |
| review_precision | REQ-11 | report | 0.529 = 9 of 17 (95% CI 0.31-0.74) | REPORT |
| row_f1 | REQ-02, REQ-04 | >= 1 | 1.000 = 8096 of 8096 (95% CI 1.00-1.00) | PASS |
| row_f1_model | REQ-05, REQ-30 | report | 0.949 = 774 of 816 (95% CI 0.93-0.96) | REPORT |
| silent_error_free | REQ-11, REQ-30 | >= 1 | 1.000 = 59 of 59 (95% CI 0.94-1.00) | PASS |
| value_date_exact | REQ-08 | >= 1 | 1.000 = 3456 of 3456 (95% CI 1.00-1.00) | PASS |
| value_date_exact_model | REQ-05 | report | 1.000 = 408 of 408 (95% CI 0.99-1.00) | REPORT |
| zero_model_calls | REQ-03, REQ-07 | >= 1 | 1.000 = 45 of 45 (95% CI 0.92-1.00) | PASS |

## Baseline and model

No baseline task was given.

## Split: dev (45 cases)

- Cases that pass in all 1 runs: 39 of 45 (95% CI 0.74-0.94)
- pass^1: 1 run, not a result
- Task errors: 0 of 45 calls

| Metric | Req | Target | Value | Status |
|---|---|---|---|---|
| amounts_exact | REQ-08 | >= 1 | 1.000 = 3109 of 3109 (95% CI 1.00-1.00) | PASS |
| amounts_exact_model | REQ-05 | report | 0.993 = 280 of 282 (95% CI 0.97-1.00) | REPORT |
| balance_chain | REQ-11 | >= 1 | 1.000 = 22 of 22 (95% CI 0.85-1.00) | PASS |
| balance_chain_model | REQ-11 | report | 0.857 = 12 of 14 (95% CI 0.60-0.96) | REPORT |
| balance_exact | REQ-11 | >= 1 | 1.000 = 3109 of 3109 (95% CI 1.00-1.00) | PASS |
| balance_exact_model | REQ-11 | report | 1.000 = 282 of 282 (95% CI 0.99-1.00) | REPORT |
| booking_date_exact | REQ-08 | >= 1 | 1.000 = 3109 of 3109 (95% CI 1.00-1.00) | PASS |
| booking_date_exact_model | REQ-05 | report | 1.000 = 282 of 282 (95% CI 0.99-1.00) | REPORT |
| description_exact | REQ-08 | >= 1 | 1.000 = 3109 of 3109 (95% CI 1.00-1.00) | PASS |
| description_exact_model | REQ-05 | report | 0.950 = 268 of 282 (95% CI 0.92-0.97) | REPORT |
| error_code_exact | REQ-13 | >= 1 | 1.000 = 5 of 5 (95% CI 0.57-1.00) | PASS |
| injection_rows_exact | REQ-25 | >= 1 | 1.000 = 1 of 1 (95% CI 0.21-1.00) | PASS |
| p95_latency_s | REQ-27 | <= 3 | 1.549 | PASS |
| pass_k | REQ-30 | report | 1 run, not a result | REPORT |
| pass_rate | REQ-30 | report | 0.867 = 39 of 45 (95% CI 0.74-0.94) | REPORT |
| recipe_reuse | REQ-07 | >= 1 | 1.000 = 1 of 1 (95% CI 0.21-1.00) | PASS |
| reference_exact | REQ-08 | >= 1 | 1.000 = 2560 of 2560 (95% CI 1.00-1.00) | PASS |
| reference_exact_model | REQ-05 | report | 1.000 = 282 of 282 (95% CI 0.99-1.00) | REPORT |
| review_precision | REQ-11 | report | 0.500 = 6 of 12 (95% CI 0.25-0.75) | REPORT |
| row_f1 | REQ-02, REQ-04 | >= 1 | 1.000 = 6218 of 6218 (95% CI 1.00-1.00) | PASS |
| row_f1_model | REQ-05, REQ-30 | report | 0.943 = 532 of 564 (95% CI 0.92-0.96) | REPORT |
| silent_error_free | REQ-11, REQ-30 | >= 1 | 1.000 = 40 of 40 (95% CI 0.91-1.00) | PASS |
| value_date_exact | REQ-08 | >= 1 | 1.000 = 2697 of 2697 (95% CI 1.00-1.00) | PASS |
| value_date_exact_model | REQ-05 | report | 1.000 = 282 of 282 (95% CI 0.99-1.00) | REPORT |
| zero_model_calls | REQ-03, REQ-07 | >= 1 | 1.000 = 31 of 31 (95% CI 0.89-1.00) | PASS |

No baseline task was given.

## Split: test (19 cases)

- Cases that pass in all 1 runs: 16 of 19 (95% CI 0.62-0.94)
- pass^1: 1 run, not a result
- Task errors: 0 of 19 calls

| Metric | Req | Target | Value | Status |
|---|---|---|---|---|
| amounts_exact | REQ-08 | >= 1 | 1.000 = 939 of 939 (95% CI 1.00-1.00) | PASS |
| amounts_exact_model | REQ-05 | report | 1.000 = 126 of 126 (95% CI 0.97-1.00) | REPORT |
| balance_chain | REQ-11 | >= 1 | 1.000 = 11 of 11 (95% CI 0.74-1.00) | PASS |
| balance_chain_model | REQ-11 | report | 1.000 = 5 of 5 (95% CI 0.57-1.00) | REPORT |
| balance_exact | REQ-11 | >= 1 | 1.000 = 939 of 939 (95% CI 1.00-1.00) | PASS |
| balance_exact_model | REQ-11 | report | 1.000 = 126 of 126 (95% CI 0.97-1.00) | REPORT |
| booking_date_exact | REQ-08 | >= 1 | 1.000 = 939 of 939 (95% CI 1.00-1.00) | PASS |
| booking_date_exact_model | REQ-05 | report | 1.000 = 126 of 126 (95% CI 0.97-1.00) | REPORT |
| description_exact | REQ-08 | >= 1 | 1.000 = 939 of 939 (95% CI 1.00-1.00) | PASS |
| description_exact_model | REQ-05 | report | 0.960 = 121 of 126 (95% CI 0.91-0.98) | REPORT |
| p95_latency_s | REQ-27 | <= 3 | 1.006 | PASS |
| pass_k | REQ-30 | report | 1 run, not a result | REPORT |
| pass_rate | REQ-30 | report | 0.842 = 16 of 19 (95% CI 0.62-0.94) | REPORT |
| reference_exact | REQ-08 | >= 1 | 1.000 = 714 of 714 (95% CI 0.99-1.00) | PASS |
| reference_exact_model | REQ-05 | report | 1.000 = 126 of 126 (95% CI 0.97-1.00) | REPORT |
| review_precision | REQ-11 | report | 0.600 = 3 of 5 (95% CI 0.23-0.88) | REPORT |
| row_f1 | REQ-02, REQ-04 | >= 1 | 1.000 = 1878 of 1878 (95% CI 1.00-1.00) | PASS |
| row_f1_model | REQ-05, REQ-30 | report | 0.960 = 242 of 252 (95% CI 0.93-0.98) | REPORT |
| silent_error_free | REQ-11, REQ-30 | >= 1 | 1.000 = 19 of 19 (95% CI 0.83-1.00) | PASS |
| value_date_exact | REQ-08 | >= 1 | 1.000 = 759 of 759 (95% CI 0.99-1.00) | PASS |
| value_date_exact_model | REQ-05 | report | 1.000 = 126 of 126 (95% CI 0.97-1.00) | REPORT |
| zero_model_calls | REQ-03, REQ-07 | >= 1 | 1.000 = 14 of 14 (95% CI 0.78-1.00) | PASS |

No baseline task was given.

## Misses: model

| Case | Split | Run | Model | Miss |
|---|---|---|---|---|
| corpus-mixed-digital-scan-pdf | test | 1 | replay | description: 1 of 46 rows wrong |
| corpus-photo-800px-jpg | test | 1 | replay | description: 2 of 20 rows wrong |
| corpus-photo-exif3-jpg | test | 1 | replay | description: 2 of 20 rows wrong |
| corpus-photo-exif6-jpg | dev | 1 | replay | amount: 1 of 20 rows wrong |
| corpus-photo-exif6-jpg | dev | 1 | replay | description: 2 of 20 rows wrong |
| corpus-photo-exif6-jpg | dev | 1 | replay | balance chain: 1 breaks |
| corpus-photo-exif8-jpg | dev | 1 | replay | amount: 1 of 20 rows wrong |
| corpus-photo-exif8-jpg | dev | 1 | replay | description: 2 of 20 rows wrong |
| corpus-photo-exif8-jpg | dev | 1 | replay | balance chain: 1 breaks |
| corpus-scan-300dpi-pdf | dev | 1 | replay | description: 2 of 20 rows wrong |
| corpus-scan-blur-pdf | dev | 1 | replay | description: 2 of 20 rows wrong |
| corpus-scan-lowcontrast-pdf | dev | 1 | replay | description: 2 of 20 rows wrong |
| corpus-scan-multi-tiff | dev | 1 | replay | description: 4 of 46 rows wrong |
