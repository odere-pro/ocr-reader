---
description: "The eval folder: the labelled cases, the thresholds, the results of the eval runs and the code that runs and scores them."
tags: [agents, eval]
timestamp: 2026-12-16T12:00:00Z
---

# eval

**Bottom line:** `eval/` holds the golden data set of `ocr-reader`, the pass thresholds and the results of the evaluation runs. The test split does not change after its digest in `eval/test.sha256`.

## Why

Each case parses one file and compares the rows with a truth CSV, with code graders only. It holds the deterministic-first rule (rule 1 of the root `AGENTS.md`) and the injection rule (REQ-25) as numbers. A fixed test split and fixed thresholds stop a tune of the result. The words come from two vault notes in `wiki/evals/`: `Golden data set.md` and `Eval operations.md`.

## How

| File | What it holds |
|---|---|
| `cases.yaml` | 69 cases: the corpus with its truth CSV, the scan and photo cassettes, `samples/`, the synthetic files and 13 seeded scans. 18 test, 51 dev. Each case names its `layout` |
| `thresholds.yaml` | The pass bars, one for each metric, with its requirement ID |
| `test.sha256` | The digest of the test case entries. `make eval hash` compares it |
| `test-files.sha256` | The digest of the bytes of the input, truth, answer and cassette files of the test split. `make eval hash` compares it |
| `RESULTS.md` | The generated results of the last run. Do not edit by hand |
| `compare/<model>/` | `RESULTS.md` and `calls.jsonl` of one model from `make eval compare`. `compare/qwen3.5-latest/` holds one real run |
| `calls.jsonl` | One row for each parse that called the model: IDs, token sums and the model time. No text |
| `evaltask/task.py` | `run_parse`: runs `wiring.build_service` on one case. Model `replay` replays the cassettes and scripted answers. A model of a `use: eval` route runs through `evaltask/routed.py`. Other names run the real local model |
| `evaltask/routed.py` | `eval_model` and `sidecar_process`: a model of a `use: eval` route runs through a sidecar with `profile = "eval"` |
| `evaltask/scorer.py` | `score`: the code graders. A miss holds counts and error codes, never document text |
| `evaltask/rowmatch.py` | `pair_rows` and `field_counts`: the row pairs and the count of each field |
| `evaltask/stamp.py` | `code_hash`: the hash of the import closure of `wiring` and `ocr_reader`, their data files and `docs/compliance/models.yaml` |
| `evaltask/split.py` | `files_digest`: the digest in `test-files.sha256`. `make eval freeze` writes it again |
| `evaltask/stats.py` | `stat_lines`: a Wilson interval for each case over its runs, a case-level interval of the row metrics, and pass^k with the flips. `mark_one_run` marks a 1-run `RESULTS.md` as not a result |
| `evaltask/notes.py` | `app_notes`: commit, code hash, model digest, spread of the pass rate, token sums and the pass count of each format |
| `evaltask/synthetic.py` | The seeded generator of `tests/fixtures/eval/`. Same seed, same bytes. The `held_out_*` files come from their own seed stream, so their rows differ from the dev files |
| `evaltask/scan_data.py`, `evaltask/scan_render.py` | The seeded generators of `tests/fixtures/eval/scans/`: 13 scanned statements of 4 fictional banks in 3 layouts, with a truth CSV and a report truth each. Same seed, same bytes |
| `evaltask/record.py`, `evaltask/record_run.py` | `make eval record MODEL=...` parses each model case with the real model and records it into its `cassette` path, with `provenance.json`. An evaluation run never writes a cassette |
| `evaltask/report_fields.py` | `report_fields_exact_model` compares six report fields with a `report.json` truth. A case with `csv_safe: true` fails when a text cell of its CSV runs as a formula |
| `evaltask/badfiles.py` | The bad files: an empty CSV, an encrypted PDF, a truncated PNG, a truncated PDF, a text with no table and a two-column CSV named `.pdf`, each with its `error_code` in `cases.yaml` |
| `tests/` | Tests of `evaltask/` with the replay model |
| `TODO.md` | The open items and the owner decisions |

- **Wrong extension:** the app routes a structured file by its content. So `camt053_named.csv` expects the truth rows and 0 model calls, not an error code.
- **Tags:** each case has a format tag and `no_model` or `model`. The tag `recipe` marks file 2 of a new layout. The tag `injection` marks a description with an instruction to the model.
- **Metrics:** `row_f1`, the field metrics and `balance_chain` count the `no_model` cases. The same names with `_model` count the `model` cases. `zero_model_calls`, `recipe_reuse`, `error_code_exact` and `injection_rows_exact` are pass or fail for each case.
- **Field metrics:** `evaltask/rowmatch.py` pairs each output row with a truth row: first by booking date and amount, then by the fewest different fields. Then `amounts_exact`, `booking_date_exact`, `value_date_exact`, `description_exact`, `reference_exact` and `balance_exact` count each field of each pair. A row with no pair counts as wrong in each field. A field that is not in the truth header has no count.
- **Statistics:** the unit is the case. A row interval in the tables counts rows as independent, so it is too narrow. Read the case-level lines in the run notes. One run is not a result: `make eval run` writes `1 run, not a result` in place of the pass^1 value.
- **Status:** the grader reads `status` and `review_reasons`. The metric `silent_error_free` fails a case with a wrong row and status `ok`. The metric `review_precision` is the share of `needs_review` cases that have a wrong row.
- **Random numbers:** `evaltask/synthetic.py` uses `random.Random` with a fixed seed for test data, not for security, so it has `# noqa: S311`.
- **Split:** a bank layout is in one split only, and so is the document of a model case. `eval/tests/test_eval_layouts.py` holds the rule. CAMT.053, OFX and MT940 are standards, so their layouts are in both splits.
- **Rules:** do not change `cases.yaml`, `thresholds.yaml` or the test split to get a pass. A new synthetic case goes to `dev`. The exception is the 3 `held_out_*` structured files: they give CAMT.053, OFX and MT940 a test case. Each reported incident becomes a synthetic case in the same change.
- **Code hash:** a change of the hash needs a new evaluation run.
- **Model digest:** each parse reads the digest of the model build before and after it. A change fails the case. A real run writes the digest and the prompt version (`PROMPT_VERSION` in `evaltask/task.py`) in its `RESULTS.md`. Copy it to `digest` in `docs/compliance/models.yaml`. To evaluate a new build, set `EVAL_ALLOW_DIGEST` to its digest: only that build runs, and only in the evaluation. The app does not call a model build that has no recorded digest ([docs/models.md](../docs/models.md)).
- **Run:** `make eval run MODEL=replay RUNS=1` runs the cassettes with no model, in about 20 s.
- **Run:** `make eval run` runs the real local model `qwen3.5:latest` 5 times. It is opt-in and slow: `make check` does not run it.
- **Run:** `make eval run MODEL=openrouter/gemma-3-27b RUNS=1` runs the cases on the evaluation route. It needs `ROUTER_API_KEY` ([docs/models.md](../docs/models.md#run-an-evaluation-on-openrouter)).
- **Run:** `make eval compare MODELS="a b"` writes `compare/<model>/RESULTS.md` and `compare/<model>/calls.jsonl` for each model.
- **Run:** `make eval labels` checks the labels. `make eval hash` checks the test case entries and the bytes of their files.
- **Run:** `make eval fixtures` writes `tests/fixtures/eval/` again from the seed.
- **Tests:** `uv run pytest eval`. `make check` runs them.
