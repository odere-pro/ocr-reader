---
name: ocr-health
description: 'Check ocr-reader is stable and fast: repeat the suite, compare fixtures with the truth baseline, time model-free parses against a budget. Use before a release, after a refactor, or when asked if the project is stable or performant.'
argument-hint: '[qa | bench [--runs N] [--budget-ms MS]]'
allowed-tools: Read, Glob, Grep, Bash(make test qa), Bash(make test all), Bash(uv run python .claude/skills/*), Bash(uv run pytest *), Bash(uv run ocr-reader doctor)
---

# ocr-health

Stable means the same result every run. Fast means each budget below holds.

## Run

```bash
make test qa                                                            # pytest twice, ruff, pyright, fixtures vs truth, doctor
make test all                                                          # prints "make test all: Ns (budget 60s)"
uv run python .claude/skills/ocr-health/scripts/bench.py           # model-free parse time per corpus file
uv run python .claude/skills/ocr-health/scripts/bench.py --runs 10 --budget-ms 25
uv run pytest -q -p no:cacheprovider tests/test_inspect_speed.py   # inspect budget 25 ms
uv run ocr-reader doctor                                           # model server, model, recipe replays
```

## Sample

```text
$ make test qa
PASS pytest run 1
PASS fixtures vs truth (tests/corpus)
PASS doctor

$ uv run python .claude/skills/ocr-health/scripts/bench.py --runs 3
hb_export.csv median_ms=7.7 max_ms=7.8 status=ok rows=46
statement.xlsx median_ms=10.3 max_ms=10.3 status=ok rows=46
0 over budget or failed (budget 50 ms median, 3 runs)
```

## Budgets

| Check | Budget | Held by |
|---|---|---|
| `make test all` CPU time | 360 s | `tests/test_suite_budget.py` |
| `make test all` wall ceiling | 300 s | `tests/test_suite_budget.py` |
| `inspect` median | 25 ms | `tests/test_inspect_speed.py` |
| Model-free parse median | 50 ms per file | `bench_test.py`, row in `docs/limits.md` |
| Fixtures vs truth | no file worse than baseline | `tests/fixtures.baseline` via `make test qa` |
| Coverage | core 90%, adapters 92% | `make test all` (`test cov`) |

## Steps

1. **Stable:** run `make test qa`. Every line must say `PASS`.
2. **Fast:** run `bench.py`. If a line says `OVER`, bisect that regression.
3. **Report:** paste the `FAIL` and `OVER` lines with the command that printed them.

## Never

- **Never raise** a budget or rewrite `tests/fixtures.baseline` to make a check pass.
