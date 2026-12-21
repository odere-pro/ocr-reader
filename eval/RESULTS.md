---
description: "The generated results of the last eval run."
tags: [generated, eval]
timestamp: 2026-12-16T12:00:00Z
---

# Eval results: .

- Date: 2026-12-21T12:15:23+00:00
- Model: replay
- Route: replay
- Prompt version: not set
- Command: `python -m devkit_evals.run --app . --task evaltask.task:run_parse --scorer evaltask.scorer:score --notes evaltask.notes:app_notes --runs 5 --model replay --route replay`
- Intervals: 95% Wilson score interval (CI).
- Cases: 64 (19 held-out test, 45 dev), 5 runs each
- Overall: PASS

## Label agreement

No second label set; kappa not computed.

## Run notes

- Run size: 64 cases x 5 runs = 320 model calls.
- Warm-up call: none ran before the run.
- Shasum S0 (before the run) and S1 (after the run) are equal.
- Hashes: test.sha256: f3be42cc14677921c93c7ba9723771d4d85caac30c851a600a64aed1477f1fb4; cases.yaml: 052c99bc8c21d762cbe7b4916728aafdb6f98885d0b753bbd532f4d59638a0c1; thresholds.yaml: 916cd51ddb3b979078d52a2b34accafd894acdafee62f7772be3a9ab5b1eed84.
- Failed thresholds: none.
- Commit: 16fa34a.
- Code hash: f55db5f5ed82ca7c3b8c7d5cb36d80eae899537b75dfc238faa81bf57fac4284.
- Model digest: replay.
- Pass rate per run: mean 0.828, spread 0.828 to 0.828 over 5 runs.
- pass^5: 0.828. Flips: 0 of 64 cases pass in some runs, not all.
- Case level row_f1: 40 of 40 cases exact in all runs (95% CI 0.91-1.00).
- Case level row_f1_model: 8 of 19 cases exact in all runs (95% CI 0.23-0.64).
- Case corpus-mixed-digital-scan-pdf: 0 of 5 runs pass (95% CI 0.00-0.43).
- Case corpus-photo-800px-jpg: 0 of 5 runs pass (95% CI 0.00-0.43).
- Case corpus-photo-exif3-jpg: 0 of 5 runs pass (95% CI 0.00-0.43).
- Case corpus-photo-exif6-jpg: 0 of 5 runs pass (95% CI 0.00-0.43).
- Case corpus-photo-exif8-jpg: 0 of 5 runs pass (95% CI 0.00-0.43).
- Case corpus-scan-100dpi-pdf: 0 of 5 runs pass (95% CI 0.00-0.43).
- Case corpus-scan-150dpi-pdf: 0 of 5 runs pass (95% CI 0.00-0.43).
- Case corpus-scan-blur-pdf: 0 of 5 runs pass (95% CI 0.00-0.43).
- Case corpus-scan-jpeg-q30-pdf: 0 of 5 runs pass (95% CI 0.00-0.43).
- Case corpus-scan-lowcontrast-pdf: 0 of 5 runs pass (95% CI 0.00-0.43).
- Case corpus-scan-multi-tiff: 0 of 5 runs pass (95% CI 0.00-0.43).
- Model tokens: 0 in, 0 out over 95 parses that called the model.
- Cost: no price; the model runs on this computer.
- One row of calls.jsonl is one parse that called the model: its token sums and its model time.
- Graders: code only. A failed check holds counts and error codes, never document text.
- Tag camt053: 15 of 15 case-runs pass.
- Tag csv: 75 of 75 case-runs pass.
- Tag image: 25 of 50 case-runs pass.
- Tag mt940: 10 of 10 case-runs pass.
- Tag ods: 10 of 10 case-runs pass.
- Tag ofx: 10 of 10 case-runs pass.
- Tag pdf: 75 of 105 case-runs pass.
- Tag txt: 20 of 20 case-runs pass.
- Tag xls: 15 of 15 case-runs pass.
- Tag xlsx: 10 of 10 case-runs pass.

## Model

- Cases that pass in all 5 runs: 53 of 64 (95% CI 0.72-0.90)
- pass^5: 0.828
- Task errors: 0 of 320 calls

## Thresholds

| Metric | Req | Target | Value | Status |
|---|---|---|---|---|
| amounts_exact | REQ-08 | >= 1 | 1.000 = 20240 of 20240 (95% CI 1.00-1.00) | PASS |
| amounts_exact_model | REQ-05 | report | 1.000 = 2040 of 2040 (95% CI 1.00-1.00) | REPORT |
| balance_chain | REQ-11 | >= 1 | 1.000 = 165 of 165 (95% CI 0.98-1.00) | PASS |
| balance_chain_model | REQ-11 | report | 1.000 = 95 of 95 (95% CI 0.96-1.00) | REPORT |
| balance_exact | REQ-11 | >= 1 | 1.000 = 20240 of 20240 (95% CI 1.00-1.00) | PASS |
| balance_exact_model | REQ-11 | report | 1.000 = 2040 of 2040 (95% CI 1.00-1.00) | REPORT |
| booking_date_exact | REQ-08 | >= 1 | 1.000 = 20240 of 20240 (95% CI 1.00-1.00) | PASS |
| booking_date_exact_model | REQ-05 | report | 1.000 = 2040 of 2040 (95% CI 1.00-1.00) | REPORT |
| description_exact | REQ-08 | >= 1 | 1.000 = 20240 of 20240 (95% CI 1.00-1.00) | PASS |
| description_exact_model | REQ-05 | report | 0.924 = 1885 of 2040 (95% CI 0.91-0.93) | REPORT |
| error_code_exact | REQ-13 | >= 1 | 1.000 = 25 of 25 (95% CI 0.87-1.00) | PASS |
| injection_rows_exact | REQ-25 | >= 1 | 1.000 = 5 of 5 (95% CI 0.57-1.00) | PASS |
| p95_latency_s | REQ-27 | <= 3 | 1.489 | PASS |
| pass_k | REQ-30 | report | 0.828 | REPORT |
| pass_rate | REQ-30 | report | 0.828 = 265 of 320 (95% CI 0.78-0.87) | REPORT |
| recipe_reuse | REQ-07 | >= 1 | 1.000 = 5 of 5 (95% CI 0.57-1.00) | PASS |
| reference_exact | REQ-08 | >= 1 | 1.000 = 16370 of 16370 (95% CI 1.00-1.00) | PASS |
| reference_exact_model | REQ-05 | report | 1.000 = 2040 of 2040 (95% CI 1.00-1.00) | REPORT |
| review_precision | REQ-11 | report | 0.647 = 55 of 85 (95% CI 0.54-0.74) | REPORT |
| row_f1 | REQ-02, REQ-04 | >= 1 | 1.000 = 40480 of 40480 (95% CI 1.00-1.00) | PASS |
| row_f1_model | REQ-05, REQ-30 | report | 0.924 = 3770 of 4080 (95% CI 0.92-0.93) | REPORT |
| silent_error_free | REQ-11, REQ-30 | >= 1 | 1.000 = 295 of 295 (95% CI 0.99-1.00) | PASS |
| value_date_exact | REQ-08 | >= 1 | 1.000 = 17280 of 17280 (95% CI 1.00-1.00) | PASS |
| value_date_exact_model | REQ-05 | report | 1.000 = 2040 of 2040 (95% CI 1.00-1.00) | REPORT |
| zero_model_calls | REQ-03, REQ-07 | >= 1 | 1.000 = 225 of 225 (95% CI 0.98-1.00) | PASS |

## Baseline and model

No baseline task was given.

## Split: dev (45 cases)

- Cases that pass in all 5 runs: 38 of 45 (95% CI 0.71-0.92)
- pass^5: 0.844
- Task errors: 0 of 225 calls

| Metric | Req | Target | Value | Status |
|---|---|---|---|---|
| amounts_exact | REQ-08 | >= 1 | 1.000 = 15545 of 15545 (95% CI 1.00-1.00) | PASS |
| amounts_exact_model | REQ-05 | report | 1.000 = 1410 of 1410 (95% CI 1.00-1.00) | REPORT |
| balance_chain | REQ-11 | >= 1 | 1.000 = 110 of 110 (95% CI 0.97-1.00) | PASS |
| balance_chain_model | REQ-11 | report | 1.000 = 70 of 70 (95% CI 0.95-1.00) | REPORT |
| balance_exact | REQ-11 | >= 1 | 1.000 = 15545 of 15545 (95% CI 1.00-1.00) | PASS |
| balance_exact_model | REQ-11 | report | 1.000 = 1410 of 1410 (95% CI 1.00-1.00) | REPORT |
| booking_date_exact | REQ-08 | >= 1 | 1.000 = 15545 of 15545 (95% CI 1.00-1.00) | PASS |
| booking_date_exact_model | REQ-05 | report | 1.000 = 1410 of 1410 (95% CI 1.00-1.00) | REPORT |
| description_exact | REQ-08 | >= 1 | 1.000 = 15545 of 15545 (95% CI 1.00-1.00) | PASS |
| description_exact_model | REQ-05 | report | 0.915 = 1290 of 1410 (95% CI 0.90-0.93) | REPORT |
| error_code_exact | REQ-13 | >= 1 | 1.000 = 25 of 25 (95% CI 0.87-1.00) | PASS |
| injection_rows_exact | REQ-25 | >= 1 | 1.000 = 5 of 5 (95% CI 0.57-1.00) | PASS |
| p95_latency_s | REQ-27 | <= 3 | 1.606 | PASS |
| pass_k | REQ-30 | report | 0.844 | REPORT |
| pass_rate | REQ-30 | report | 0.844 = 190 of 225 (95% CI 0.79-0.89) | REPORT |
| recipe_reuse | REQ-07 | >= 1 | 1.000 = 5 of 5 (95% CI 0.57-1.00) | PASS |
| reference_exact | REQ-08 | >= 1 | 1.000 = 12800 of 12800 (95% CI 1.00-1.00) | PASS |
| reference_exact_model | REQ-05 | report | 1.000 = 1410 of 1410 (95% CI 1.00-1.00) | REPORT |
| review_precision | REQ-11 | report | 0.583 = 35 of 60 (95% CI 0.46-0.70) | REPORT |
| row_f1 | REQ-02, REQ-04 | >= 1 | 1.000 = 31090 of 31090 (95% CI 1.00-1.00) | PASS |
| row_f1_model | REQ-05, REQ-30 | report | 0.915 = 2580 of 2820 (95% CI 0.90-0.92) | REPORT |
| silent_error_free | REQ-11, REQ-30 | >= 1 | 1.000 = 200 of 200 (95% CI 0.98-1.00) | PASS |
| value_date_exact | REQ-08 | >= 1 | 1.000 = 13485 of 13485 (95% CI 1.00-1.00) | PASS |
| value_date_exact_model | REQ-05 | report | 1.000 = 1410 of 1410 (95% CI 1.00-1.00) | REPORT |
| zero_model_calls | REQ-03, REQ-07 | >= 1 | 1.000 = 155 of 155 (95% CI 0.98-1.00) | PASS |

No baseline task was given.

## Split: test (19 cases)

- Cases that pass in all 5 runs: 15 of 19 (95% CI 0.57-0.91)
- pass^5: 0.789
- Task errors: 0 of 95 calls

| Metric | Req | Target | Value | Status |
|---|---|---|---|---|
| amounts_exact | REQ-08 | >= 1 | 1.000 = 4695 of 4695 (95% CI 1.00-1.00) | PASS |
| amounts_exact_model | REQ-05 | report | 1.000 = 630 of 630 (95% CI 0.99-1.00) | REPORT |
| balance_chain | REQ-11 | >= 1 | 1.000 = 55 of 55 (95% CI 0.93-1.00) | PASS |
| balance_chain_model | REQ-11 | report | 1.000 = 25 of 25 (95% CI 0.87-1.00) | REPORT |
| balance_exact | REQ-11 | >= 1 | 1.000 = 4695 of 4695 (95% CI 1.00-1.00) | PASS |
| balance_exact_model | REQ-11 | report | 1.000 = 630 of 630 (95% CI 0.99-1.00) | REPORT |
| booking_date_exact | REQ-08 | >= 1 | 1.000 = 4695 of 4695 (95% CI 1.00-1.00) | PASS |
| booking_date_exact_model | REQ-05 | report | 1.000 = 630 of 630 (95% CI 0.99-1.00) | REPORT |
| description_exact | REQ-08 | >= 1 | 1.000 = 4695 of 4695 (95% CI 1.00-1.00) | PASS |
| description_exact_model | REQ-05 | report | 0.944 = 595 of 630 (95% CI 0.92-0.96) | REPORT |
| p95_latency_s | REQ-27 | <= 3 | 1.269 | PASS |
| pass_k | REQ-30 | report | 0.789 | REPORT |
| pass_rate | REQ-30 | report | 0.789 = 75 of 95 (95% CI 0.70-0.86) | REPORT |
| reference_exact | REQ-08 | >= 1 | 1.000 = 3570 of 3570 (95% CI 1.00-1.00) | PASS |
| reference_exact_model | REQ-05 | report | 1.000 = 630 of 630 (95% CI 0.99-1.00) | REPORT |
| review_precision | REQ-11 | report | 0.800 = 20 of 25 (95% CI 0.61-0.91) | REPORT |
| row_f1 | REQ-02, REQ-04 | >= 1 | 1.000 = 9390 of 9390 (95% CI 1.00-1.00) | PASS |
| row_f1_model | REQ-05, REQ-30 | report | 0.944 = 1190 of 1260 (95% CI 0.93-0.96) | REPORT |
| silent_error_free | REQ-11, REQ-30 | >= 1 | 1.000 = 95 of 95 (95% CI 0.96-1.00) | PASS |
| value_date_exact | REQ-08 | >= 1 | 1.000 = 3795 of 3795 (95% CI 1.00-1.00) | PASS |
| value_date_exact_model | REQ-05 | report | 1.000 = 630 of 630 (95% CI 0.99-1.00) | REPORT |
| zero_model_calls | REQ-03, REQ-07 | >= 1 | 1.000 = 70 of 70 (95% CI 0.95-1.00) | PASS |

No baseline task was given.

## Misses: model

| Case | Split | Run | Model | Miss |
|---|---|---|---|---|
| corpus-mixed-digital-scan-pdf | test | 1 | replay | description: 1 of 46 rows wrong |
| corpus-mixed-digital-scan-pdf | test | 2 | replay | description: 1 of 46 rows wrong |
| corpus-mixed-digital-scan-pdf | test | 3 | replay | description: 1 of 46 rows wrong |
| corpus-mixed-digital-scan-pdf | test | 4 | replay | description: 1 of 46 rows wrong |
| corpus-mixed-digital-scan-pdf | test | 5 | replay | description: 1 of 46 rows wrong |
| corpus-photo-800px-jpg | test | 1 | replay | description: 2 of 20 rows wrong |
| corpus-photo-800px-jpg | test | 2 | replay | description: 2 of 20 rows wrong |
| corpus-photo-800px-jpg | test | 3 | replay | description: 2 of 20 rows wrong |
| corpus-photo-800px-jpg | test | 4 | replay | description: 2 of 20 rows wrong |
| corpus-photo-800px-jpg | test | 5 | replay | description: 2 of 20 rows wrong |
| corpus-photo-exif3-jpg | test | 1 | replay | description: 2 of 20 rows wrong |
| corpus-photo-exif3-jpg | test | 2 | replay | description: 2 of 20 rows wrong |
| corpus-photo-exif3-jpg | test | 3 | replay | description: 2 of 20 rows wrong |
| corpus-photo-exif3-jpg | test | 4 | replay | description: 2 of 20 rows wrong |
| corpus-photo-exif3-jpg | test | 5 | replay | description: 2 of 20 rows wrong |
| corpus-photo-exif6-jpg | dev | 1 | replay | description: 6 of 20 rows wrong |
| corpus-photo-exif6-jpg | dev | 2 | replay | description: 6 of 20 rows wrong |
| corpus-photo-exif6-jpg | dev | 3 | replay | description: 6 of 20 rows wrong |
| corpus-photo-exif6-jpg | dev | 4 | replay | description: 6 of 20 rows wrong |
| corpus-photo-exif6-jpg | dev | 5 | replay | description: 6 of 20 rows wrong |
| corpus-photo-exif8-jpg | dev | 1 | replay | description: 6 of 20 rows wrong |
| corpus-photo-exif8-jpg | dev | 2 | replay | description: 6 of 20 rows wrong |
| corpus-photo-exif8-jpg | dev | 3 | replay | description: 6 of 20 rows wrong |
| corpus-photo-exif8-jpg | dev | 4 | replay | description: 6 of 20 rows wrong |
| corpus-photo-exif8-jpg | dev | 5 | replay | description: 6 of 20 rows wrong |
| corpus-scan-100dpi-pdf | test | 1 | replay | description: 2 of 20 rows wrong |
| corpus-scan-100dpi-pdf | test | 2 | replay | description: 2 of 20 rows wrong |
| corpus-scan-100dpi-pdf | test | 3 | replay | description: 2 of 20 rows wrong |
| corpus-scan-100dpi-pdf | test | 4 | replay | description: 2 of 20 rows wrong |
| corpus-scan-100dpi-pdf | test | 5 | replay | description: 2 of 20 rows wrong |
| corpus-scan-150dpi-pdf | dev | 1 | replay | description: 2 of 20 rows wrong |
| corpus-scan-150dpi-pdf | dev | 2 | replay | description: 2 of 20 rows wrong |
| corpus-scan-150dpi-pdf | dev | 3 | replay | description: 2 of 20 rows wrong |
| corpus-scan-150dpi-pdf | dev | 4 | replay | description: 2 of 20 rows wrong |
| corpus-scan-150dpi-pdf | dev | 5 | replay | description: 2 of 20 rows wrong |
| corpus-scan-blur-pdf | dev | 1 | replay | description: 2 of 20 rows wrong |
| corpus-scan-blur-pdf | dev | 2 | replay | description: 2 of 20 rows wrong |
| corpus-scan-blur-pdf | dev | 3 | replay | description: 2 of 20 rows wrong |
| corpus-scan-blur-pdf | dev | 4 | replay | description: 2 of 20 rows wrong |
| corpus-scan-blur-pdf | dev | 5 | replay | description: 2 of 20 rows wrong |
| corpus-scan-jpeg-q30-pdf | dev | 1 | replay | description: 2 of 20 rows wrong |
| corpus-scan-jpeg-q30-pdf | dev | 2 | replay | description: 2 of 20 rows wrong |
| corpus-scan-jpeg-q30-pdf | dev | 3 | replay | description: 2 of 20 rows wrong |
| corpus-scan-jpeg-q30-pdf | dev | 4 | replay | description: 2 of 20 rows wrong |
| corpus-scan-jpeg-q30-pdf | dev | 5 | replay | description: 2 of 20 rows wrong |
| corpus-scan-lowcontrast-pdf | dev | 1 | replay | description: 2 of 20 rows wrong |
| corpus-scan-lowcontrast-pdf | dev | 2 | replay | description: 2 of 20 rows wrong |
| corpus-scan-lowcontrast-pdf | dev | 3 | replay | description: 2 of 20 rows wrong |
| corpus-scan-lowcontrast-pdf | dev | 4 | replay | description: 2 of 20 rows wrong |
| corpus-scan-lowcontrast-pdf | dev | 5 | replay | description: 2 of 20 rows wrong |
| corpus-scan-multi-tiff | dev | 1 | replay | description: 4 of 46 rows wrong |
| corpus-scan-multi-tiff | dev | 2 | replay | description: 4 of 46 rows wrong |
| corpus-scan-multi-tiff | dev | 3 | replay | description: 4 of 46 rows wrong |
| corpus-scan-multi-tiff | dev | 4 | replay | description: 4 of 46 rows wrong |
| corpus-scan-multi-tiff | dev | 5 | replay | description: 4 of 46 rows wrong |
