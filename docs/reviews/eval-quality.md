---
description: "Review of the eval set: how well the eval verdict shows the real output quality, with findings and the top 5 changes."
tags: [eval, docs]
timestamp: 2026-12-21T12:00:00Z
---

# Review: eval quality

**Bottom line:** do not trust the evaluation verdict as a measure of output quality yet. The model-free part is sound. The model part does not measure what a user sees.

- **Verdict, model-free cases:** trustworthy for regressions. 37 cases, exact row match, 0 model calls. One near-copy layout sits in both splits.
- **Verdict, model cases:** not trustworthy. The grader ignores `status`, so a silent error cannot fail the evaluation. The replay run uses stale cassettes with no model build, and gives one run only.
- **Proof:** the replay result stayed at 47 of 56 before and after the `model_text_verified` gate. That gate moved all 17 scan and photo cases to `needs_review`.

## Quickstart

```bash
make eval hash && make eval run MODEL=replay RUNS=1   # 47 of 56 pass, failed thresholds: none (2026-12-21, commit aac944b)
uv run pytest eval/tests -q                       # 32 passed
git checkout eval/RESULTS.md eval/calls.jsonl     # the run rewrites them; this review keeps the committed copies
```

## Findings

| # | Finding | Evidence | Risk | Suggested fix | Effort |
|---|---|---|---|---|---|
| F1 | The scorer never reads `status` or `review_reasons`. A wrong row with status `ok` scores the same as one with `needs_review` | `eval/evaltask/scorer.py:101#336aaa01`, `eval/evaltask/task.py:74#8b3621d2` | High: the worst outcome, a silent error, is not in the eval | Add metric `silent_error_free` (min 1.0): a case fails when its rows differ from the truth and status is `ok` | S |
| F2 | No metric counts needless reviews. In the real run, 6 of 17 model files are 100% right but `needs_review` | `src/domain/checks/gates/gates.py:46#2ffc849d`; the real-model run report of 2026-12-21, outside git | High: a gate that flags every file passes F1 for free | Add `review_precision` (report): share of `needs_review` cases with a row miss. Add `straight_through_rate` | S |
| F3 | Replay disagrees with the real model on 5 of 17 model cases. Replay fails `scan_300dpi` and `scan_multi`, the real run of 2026-12-16 passes them. Replay passes `scan_150dpi.pdf`, `.webp`, `jpeg_q30`, real fails | `eval/RESULTS.md` vs `eval/compare/qwen3.5-latest/RESULTS.md` | High: 47 of 56 (replay) and 45 of 56 (real) look close only because errors cancel | Record cassettes again with today's model. Label replay results "regression of the code path", not "model quality" | M |
| F4 | Cassettes hold no model digest, prompt version or date. All came in one commit, `8d987fa` on 2026-11-29. `ReplayOCR` ignores the prompt; the text replay matches the system prompt only | `src/adapters/models/replay.py:43#ec17700b`, `src/adapters/models/replay.py:63#163fa5fc` | Medium: a vision prompt change or a new model build does not move the replay score | Write `cassette.json` (model, digest, prompt hash, date) at record time. Fail replay when the prompt hash differs | M |
| F5 | The model digest in `RESULTS.md` is read from Ollama when the report is written, not from the parses. `Prompt version: not set` | `eval/evaltask/notes.py:27#570867c5`, `eval/RESULTS.md:12#802baa80` | Medium: subtly-wrong #3, label drift between the run and its record | Take the digest from `ProcessMetadata` of each parse. Set the prompt version from one constant | S |
| F6 | A real eval of a new model build cannot run. The eval builds the service through `DigestGuard`, which refuses a build with no record. The record is written only after an eval | `src/wiring.py:181#9c9c3004`, `src/adapters/models/digest.py:46#1d1f5feb` | Medium: the owner must edit `models.yaml` before the eval, so the record no longer proves an eval ran | Pass an `eval` digest override in `config_for` that allows one named digest and writes it to `RESULTS.md` | S |
| F7 | One run per result. `pass_k` equals `pass_rate` at k = 1. The committed replay and real runs both say `1 runs each` | `eval/RESULTS.md:15#09ea4883`, `eval/evaltask/notes.py:38#e805c8e5` | Medium: one real run is not a result; spread 0.804 to 0.804 is no spread | Run the real model 5 times (`RUNS=5`, the default) before a decision. Report pass^5 and the per-case flip count | M (CPU time) |
| F8 | Confidence intervals count rows, not cases. `row_f1_model` 0.912 (CI 0.89-0.93) treats 816 row counts as independent | `eval/compare/qwen3.5-latest/RESULTS.md`, `eval/evaltask/scorer.py:43#78a89ae2` | Medium: the interval is too narrow. 15 of 17 model cases are one document | Report case-level CI next to the row CI, or resample whole cases | S |
| F9 | 15 of 17 model cases share one identical 20-row truth file. The other 2 share the truth of `hb_export.csv` | `shasum tests/corpus/*.truth.csv` (hash `c1d7d12640`, 15 files) | High: the vision path is measured on 2 documents. The test split repeats dev documents in other renders | Add 10 or more different scanned statements, other banks and layouts. Keep each document in one split | L |
| F10 | `amounts_exact` and `dates_exact` compare multisets of all values in the file, not values per row | `eval/evaltask/scorer.py:46#316e0454`, `eval/evaltask/scorer.py:33#1ee21c6c` | Medium: two swapped amounts score 1.000 | Pair rows by date and description first, then compare each field | S |
| F11 | Text fields have no own metric. `row_f1` matches the whole row, so `CIRKLE K` read as `CIRCLE K` is one missing plus one extra row. Real run: amounts 1.000, dates 1.000, rows 0.912, so all misses are text | `eval/evaltask/scorer.py:43#78a89ae2` | Medium: the report does not name text as the weak field | Add `description_exact_model` and `reference_exact_model` (per row, paired as in F10) | S |
| F12 | `balance_chain` reads the pipeline's own `balance_links` and `balance_breaks`. It does not compare the balances with the truth | `eval/evaltask/scorer.py:57#0aa44a9b` | Low: it checks inner consistency, not correctness | Add `balance_exact` over the paired rows | S |
| F13 | Fields outside the 7 truth columns are not scored: bank, account, period, opening and closing balance, CSV formula safety. 9 truth files have only 4 or 5 columns | `eval/evaltask/task.py:77#0994e0bc`, truth headers in `tests/corpus/` | Medium: a wrong account or period passes | Add a `report` truth (bank, account, period, balances) for each case | M |
| F14 | Bad files: 1 case (`protected.pdf`). Injection: 1 CSV case with a scripted answer, so replay never asks a model to resist it. No injection text in a scan or photo | `eval/cases.yaml` ids `corpus-protected-pdf`, `synthetic-injection`; `eval/evaltask/scorer.py:119#53325872` | High: the model reads scan text, and no case puts an instruction there | Add cases: empty, corrupt, wrong extension, huge, zip bomb, password; an injection line printed in a scanned statement | M |
| F15 | Coverage gaps: CAMT.053, OFX and MT940 have 1 dev case each and no test case. No HEIC (`pillow-heif` missing). 5 sample scans have no cassette | `tests/corpus/MANIFEST.json` `skipped`, `eval/TODO.md:16#df6e8c98` | Medium | Add one test case per structured format. Record the 5 sample scans | S |
| F16 | Near-copy layouts span the splits: `samples/formats/*` (6 in test) use the layouts of `tests/corpus/*` (dev), and `samples/bench/*` (test) mirror `samples/statements/*` (dev) | `eval/cases.yaml` ids `samples-formats-*`, `samples-bench-*` | Medium: the test split re-checks code paths tuned on dev | Treat the layout as the unit of the split. Add an overlap check on layout and truth hash | S |
| F17 | `make eval hash` hashes the case entries, not the input, truth or cassette bytes | `devkit_evals.cases.held_out_digest` (hashes `digest_view`) | Medium: an edit of a test truth CSV keeps the hash | Add the bytes of each `file`, `truth` and `cassette` to the digest | S |
| F18 | `p95_latency_s` (max 3.0 s) comes from the replay run. A real run gives 190 s | `eval/thresholds.yaml:30#8292ead7` | Low: the bar measures only code time | Set a separate real-model bar, as `eval/TODO.md` asks | S |
| F19 | The committed `RESULTS.md` is from commit `0edc195`. The code hash at `aac944b` is different | `eval/RESULTS.md:29#0eec15be` | Low: the rule "a new code hash needs a new run" is not checked | Add a check that fails when the code hash differs from the committed results | S |
| F20 | `make test model` "no silent errors" passes for all 17 files because all 17 are `needs_review`. 8 xfail marks are `strict=False` | `tests/e2e/conftest.py:96#c6529dd5`, `tests/e2e/test_model_e2e.py:26#4687ca12` | Medium: an xfail that starts to pass stays silent | Set `strict=True`. Count review precision there too (F2) | S |

## Top 5 changes

1. **Score the status (F1, F2):** add `silent_error_free` with min 1.0 and `review_precision` as a report metric.
2. **Record the cassettes again with provenance (F3, F4, F5):** store the model digest, prompt hash and date. Fail replay on a prompt change.
3. **Add different documents (F9, F14):** add 10 or more scanned statements of other banks. Add bad files and a scan with an injection line.
4. **Score fields per row (F10, F11, F12):** pair the rows, then score amount, date, description, reference and balance alone.
5. **Make a real run a result (F6, F7, F8):** allow one named digest in the evaluation. Run 5 times. Report pass^5 and a case-level interval.

## Fix status

**Bottom line:** 19 of 20 findings have a fix on `main` and an evaluation-visible proof. F15 waits for a photo case in the iPhone image format and for the 2 bench scans.

The replay numbers come from one run at `da48eb3` with the 14 new cassettes and a local freeze of the split. The owner has not frozen the split yet.

| # | Status | Proof |
|---|---|---|
| F1, F2 | Fixed: `2af0c68` | With the status forced to `ok`, `silent_error_free` drops to 23 of 34 model cases. Replay gives 1.000 and `review_precision` 11 of 31 |
| F3, F4 | Fixed: `16fa34a`, `46fabe1` | Each cassette holds `provenance.json`. Replay refuses another prompt set. The 14 new cassettes replay the recorded status and row count on 14 of 14 cases |
| F5, F19 | Fixed: `fcef940` | `RESULTS.md` shows `Prompt version: prompts@6c28b93f96c3042a`. A digest change during a parse fails the case |
| F6 | Fixed: `81c86fe` | `EVAL_ALLOW_DIGEST` runs one named build. No real run with a new build was needed |
| F7, F8 | Fixed: `525cdb3` | The 5-run real result gives pass^5 0.812, 2 flips and `row_f1_model` 21 of 34 cases exact in all runs (95% CI 0.45-0.76) |
| F9 | Fixed: `181147a`, `3500b67` | 13 seeded scans of 4 banks and 3 layouts. The 4 test scans give `row_f1_model` 1.000 |
| F10, F11, F12 | Fixed: `1ae3ca6` | Fields are scored on paired rows. All 32 field errors of the replay are descriptions |
| F13 | Fixed: `eeab364` | `report_fields_exact_model` 0.897. On 8 of 13 scans the app gives the first booking date, not the printed period start. A disabled formula escape fails `csv_safe` |
| F14 | Fixed: `e24b889`, `351d0cd` | 7 bad-file cases give a stable error code. The injection scan keeps every amount, but its description takes the amount text, so `injection_rows_exact` fails |
| F15 | Partly fixed: `e24b889`, `3500b67` | CAMT.053, OFX and MT940 have test cases. `photo_page1.jpg` is a case. HEIC and 2 bench scans stay open in `eval/TODO.md` |
| F16 | Fixed: `3500b67` | Tests fail when a bank layout or a model document is in both splits. The owner froze the 18 test cases |
| F17 | Fixed: `df4db5b` | `make eval hash` checks the bytes of the test files |
| F18, F20 | Fixed: `8d0b960` | The result prints the p95 model parse time. The e2e xfails are strict, and the e2e report shows review precision |

## Answers to the brief

- **Q1, metrics:** F1, F10 to F13 and F18 list the metrics that pass while the output is wrong.
- **Q2, status:** the evaluation does not score `status`. Only `tests/e2e` measures silent errors (F1, F20).
- **Q3, coverage and splits:** F9, F14 to F17. Dev and test are separate case lists with a digest, but documents and layouts cross the split.
- **Q4, text fields:** only inside the exact row match (F11). The `CIRKLE K` misread shows as 2 missing and 2 extra rows.
- **Q5, replay:** 19 of 56 cases call a model. All 17 cassette cases replay answers from 2026-11-29 with no digest (F3, F4, F6).
- **Q6, statistics:** 1 run in each committed result. Wilson intervals over rows (F7, F8).
- **Q7, e2e and evaluation:** `make test model` scores status and row accuracy per file. The evaluation scores neither status nor review (F1, F20).

## Sources

- **Vault note `wiki/evals/Golden data set.md`:** no scenario in more than a third of cases; remove near-duplicates; test never built from build material (F9, F16).
- **Vault note `wiki/evals/Eval operations.md`:** "A run can end `ok` and still be wrong" (F1); model upgrade with intervals and pass^k (F6, F7).
- **Vault note `wiki/evals/Eval risks.md`:** runs counted as independent (F8); average hides flakiness (F7); stale set (F3).

## See also

- **Evaluation folder:** `eval/AGENTS.md`, `eval/TODO.md`.
- **Limits:** `docs/limits.md`.
