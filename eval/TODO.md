---
description: "Open items of eval: the owner decisions on the bars of the model cases and the missing cassettes."
tags: [todo, eval]
timestamp: 2026-12-16T12:00:00Z
---

# TODO: eval

**Bottom line:** 5 open items. Remove an item when it is done.

| Item | Why it is open | Who decides |
|---|---|---|
| Confirm the freeze of the test split | The digests in `test.sha256` and `test-files.sha256` came from an agent. The split now keeps each bank layout and each model document in one split, so the digests do not match. The eval-kit rule is that the owner freezes the split. Check the 18 test cases, then run `uv run python -m devkit_evals.labels freeze --app .` and `make test-hash-freeze` | owner |
| Set the bars of the model cases | `row_f1_model`, `amounts_exact_model`, `dates_exact_model`, `balance_chain_model`, `pass_rate` and `pass_k` are `report: true`. The replay run gives `row_f1_model` 0.949 and `pass_rate` 0.839. One real run of `qwen3.5:latest` gives 0.912 and 0.804 (`compare/qwen3.5-latest/RESULTS.md`). REQ-30 asks for row accuracy 0.985 with the real model | owner |
| Set the time bar of a real-model run | `p95_latency_s` is 3.0 s from the replay run. One real run of `qwen3.5:latest` gives a p95 of 190 s, so `make eval` fails this bar. Set a separate bar for the real model, or keep 3.0 s for the replay run only | owner |
| Add the 2 bench scans | `landscape_panel_scan.pdf` and `sections_scan.pdf` in `samples/bench/` share `truth.standard.csv` with the dev case `samples-bench-sections-pdf`, and their layouts are in the test split. A case for them breaks the split rule. Give them their own truth, or move the bench layouts to one split | owner |
| Add a second label set | `cases.yaml` has no `second` labels, so the results show no kappa. The vault note "Golden data set" asks for a second labeller on about 20% of the cases | owner |
