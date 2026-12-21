---
name: ocr-eval
description: 'Run the ocr-reader evals (make eval run, eval-compare, test-hash) and read the verdict and failed thresholds from eval/RESULTS.md. Use after a change to a prompt, a model or the eval cases, or when asked how well the model works.'
argument-hint: '[run --model M | compare --models "A B" | hash | results]'
allowed-tools: Read, Glob, Grep, Bash(uv run python .claude/skills/ocr-eval/scripts/evals.py *), Bash(make eval *), Bash(make eval hash)
---

# ocr-eval

Run the evals through `make`. Read the verdict from `eval/RESULTS.md`. The script never edits a file. The `make` targets write `eval/RESULTS.md`, `eval/calls.jsonl` and `eval/compare/`.

## Run

```bash
uv run python .claude/skills/ocr-eval/scripts/evals.py results                                 # verdict and failed thresholds
uv run python .claude/skills/ocr-eval/scripts/evals.py hash                                    # make eval hash: the held-out cases did not change
uv run python .claude/skills/ocr-eval/scripts/evals.py run --model replay --runs 1             # make eval run with the recorded model answers
uv run python .claude/skills/ocr-eval/scripts/evals.py run                                     # make eval run with the local model, 5 runs
uv run python .claude/skills/ocr-eval/scripts/evals.py compare --models "replay qwen3.5:latest" # make eval compare
uv run python .claude/skills/ocr-eval/scripts/evals.py run --dry-run                           # print the make command only
```

## Sample

```text
$ uv run python .claude/skills/ocr-eval/scripts/evals.py results
Model: replay
Route: replay
Overall: PASS
Model digest: replay.
```

## Steps

1. **Hash:** run `hash` first. If it fails, the held-out cases changed. Stop and tell the owner.
2. **Replay:** run `run --model replay --runs 1`. It needs no model server.
3. **Model:** run `run` only when Ollama runs on loopback. It takes minutes.
4. **Read:** run `results`. Exit 0 is a pass. Exit 1 is a failed threshold or a `STALE` line. Exit 2 is a missing file. A `STALE` line means the code changed after the run: run the evaluation again.
5. **Report:** quote the `Overall` line, the model digest and each line that starts with `FAIL`.

## Never

- **Never edit** `eval/test.sha256`, `eval/thresholds.yaml` or `eval/RESULTS.md` to make a run pass.
- **Never run** a route of `use: eval` without the owner. It sends synthetic files off this computer.
