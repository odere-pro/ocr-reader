---
description: "Make targets: what each target does and the facts behind it."
tags: [spec, docs]
timestamp: 2026-12-12T01:42:42Z
---

# Make targets

Each `make` target, what it does and the facts behind it. The short list is in the README Development section.

## How to call a target

Each target is a command in a group: `make <group> <command> [PARAMETER=value ...]`. Only `make help` and `make check` have no group. `mk/help.mk` holds the groups.

| Group | Holds |
|---|---|
| `app` | Run the app on files: `try`, `parse`, `inspect`, `validate`, `rebuild`, `doctor`, the recipes and the dashboard |
| `server` | The background servers: `start`, `stop`, `restart`, `status`, `clean`, `api`, `mcp` |
| `dev` | Set up and land a change: `setup`, `format`, `ci`, `verify`, `slice`, `land`, `commit-lint`, `meta`, `ui` |
| `test` | The tests: `all`, `run`, `fast`, `changed`, `timing`, `cov`, `skills`, `model`, `qa`, `qa-baseline`, `golden`, `ui` |
| `lint` | The lints: `all`, `types`, `kit`, `structure`, `code`, `layers`, `tests`, `context`, `ste` |
| `eval` | The evals: `run`, `record`, `compare`, `labels`, `hash`, `freeze`, `fixtures` |
| `image` | The containers: `build`, `test`, `scan`, `up`, `down` |

- **Help of a group:** `make <group>` or `make <group> help`.
- **Wrong name:** a command that is not in the group, or an old name such as `make app parse`, stops with one line and exit 2.

## Quickstart

```bash
make app try
make app parse
make check
```

## Run the app

Run each `ocr-reader` command from `make`. Every parameter is optional. An unset parameter adds no flag, so the CLI default applies. `make app help` prints this list.

| Target | Runs | Default input |
|---|---|---|
| `app try` | `app doctor`, then `app parse` of the bundled sample against its truth file | `samples/csv/sample.csv` |
| `app parse` | `ocr-reader parse IN` | `IN=samples/statements` |
| `app inspect`, `app validate` | `ocr-reader inspect FILE`, `ocr-reader validate FILE` | `FILE=samples/csv/sample.csv` |
| `app rebuild` | `ocr-reader rebuild JOB` | the newest job folder in `OUT` |
| `app doctor` | `ocr-reader doctor` | none |
| `app recipes`, `app recipe`, `app recipe-test` | `ocr-reader recipes list`, `show ID`, `test` | none |
| `app share-runs`, `app dash` | `ocr-reader share-runs`, `ocr-reader dash` | `OUT=out` |
| `app help`, `app cli` | this list; `ocr-reader CMD --help` | every command |

| Parameter | CLI option |
|---|---|
| `IN`, `FILE`, `JOB`, `ID` | the input file, folder, job folder or recipe id |
| `OUT`, `CONFIG`, `MODEL` | `--out`, `--config`, `--model` |
| `EXPECTED`, `EXPECTED_SUFFIX`, `DIALECT` | `--expected`, `--expected-suffix`, one `--dialect` for each word |
| `PAGES`, `CURRENCY`, `TIMEOUT`, `FORMAT` | `--pages`, `--currency`, `--timeout`, `--format` |
| `DATES=day` or `DATES=month` | `--day-first` or `--month-first` |
| `WIDE`, `AGENTS`, `LEARN`, `FORCE_OCR`, `CACHE`, `SHARE_RUN`, `M1` | `1` gives the option, `0` gives its `--no-` form |
| `DB`, `PORT` | `--db`, `--port` of `app dash` |
| `ARGS` | any other text, passed as it is |

- **Own statements:** put them in `samples/statements/`. Git ignores that folder. Or pass `IN=` and `OUT=` with paths outside the repo. A leading `~` works.
- **Exit code:** the code of the CLI: 0 verified, 2 needs review, 1 failed. A missing input stops with one line and exit 2.
- **Parity:** `tests/test_make_run.py` fails when a CLI option has no parameter.
- **Example:** `make app parse IN=~/bank OUT=~/ocr-out CURRENCY=SEK PAGES=1-3 LEARN=0`.

## Build and check

| Target | What it does |
|---|---|
| `help`, `<group> help` | `make help` lists the groups and their commands. `make <group>` or `make <group> help` lists the commands of one group with their help. The text comes from the `## ` comment after each target. `tests/test_make_targets.py` fails when a command is in no group or has no help line. |
| `dev setup` | Install the package, every extra and the dev tools. |
| `dev ui`, `test ui` | `dev ui` runs `npm ci --ignore-scripts` in `dashboard-ui/`, then builds the dashboard pages into `src/adapters/dashboard/static/`. Commit the source and the build together. `test ui` checks the types and runs the Vitest tests. Both need Node, so `make check` runs neither. |
| `dev site-data` | Writes the facts of the code to `site/data/`. `make check` fails when a file there is old. |
| `dev site`, `dev site-build`, `test site`, `test site-e2e` | `dev site` previews the public site with reload. `dev site-build` installs the packages of `site/`, builds the pages and checks each link. `test site` checks the types and runs the Vitest tests. `test site-e2e` tests the built pages in a browser. All need Node, so `make check` runs none. |
| `dev format` | Rewrite code to the ruff style and apply the safe lint fixes. |
| `dev ci` | Run lint (with pyright), typecheck and test. Stop at the first failure. |
| `test all` | Run `test run` and print its CPU time and wall time. Fail above `TEST_CPU_BUDGET` CPU seconds or `TEST_WALL_CEILING` wall seconds. Then run the two coverage gates. Machine load changes the wall time, but not much the CPU time. |
| `test run` | Run the suite without the timing tests, then the timing tests, with no budget. |
| `test cov` | Check two gates over the data of one `pytest --cov` run: core (domain, application) and adapters (adapters, security, wiring, entry module). Both always run. Each fails under its minimum. |
| `test timing` | Run the wall-clock budgets one test at a time and without coverage. Beside the parallel suite, they would measure the other workers. A failure is real, or the machine is busy. |
| `test fast` | No coverage. Run the last failures first (`--lf --ff`). Stop at the first failure. Skip the slow, timing and model tests. |
| `test changed` | Run the tests that the change since `BASE` (default `main`) reaches: the changed test files, the `tests/` folder of each changed feature, and each test that imports a changed module. `select_tests.py` of the `ocr-verify` skill picks them. |
| `dev verify` | Run `ruff check` and `ruff format --check` on the changed Python files, then `test changed`. |
| `dev slice` | Fail when one commit since `BASE` adds over 300 production lines in `src/`. Tests, docs and pure moves (git rename detection) do not count. `REPORT=1` prints the counts and exits 0. |
| `dev land` | Stop on open changes. Run `check`. Then fast-forward `main` to the current branch, in the worktree that holds `main`. It never pushes and never merges. |
| `test skills` | Run the skill script tests. `make test skills SKILL=ocr-map` runs one skill. |
| `lint types` | Run pyright over the folders of `[tool.pyright]` in `pyproject.toml`. |
| `lint structure` | Run the kit `lint_structure`: each feature folder has `AGENTS.md`, `TODO.md` and tests. `devkit.toml [structure]` sets the roots. |
| `lint code` | Run the kit `lint_code`: no comment and no docstring in the Python code. |
| `lint context` | Run `devkit_context check` (front matter, folder docs, context layers) and `devkit_context validate` over each tracked Markdown file except the cassettes. Fail on a FAIL finding. A CV-04 WARN only prints. |
| `lint layers` | Run `lint-imports`: the import contracts in `[tool.importlinter]` of `pyproject.toml` (layers, core libraries, composition root, interfaces). |
| `lint tests` | Run `devkit_lints.lint_tests`: the test-quality rules of the kit, for example no sleep and no skip without a reason. |
| `check` | Run `test all`, `lint all`, `lint structure`, `lint code`, `lint context`, `lint layers` and `lint tests`. It leaves out the kit regulation check. |
| `lint kit` | Run each agentic-dev-kit check in `KIT_CHECKS`. Print the last line of each, or the last 20 lines of a failure. Fail if one check fails. |
| `dev commit-lint` | Run the kit shape lint, the kit STE lint, then the ocr-reader rules. Give `RANGE=main..HEAD` or `FILE=msg`. |
| `lint ste` | Check the docs for Simplified Technical English, one profile for each kind of file. The terms come from `docs/glossary.md`. |
| `test qa` | Run the item-level stability suite. Every step runs, and the target fails at the end if one step failed. The target does not call `test all`. |
| `test qa-baseline` | Write the fixture baseline `tests/fixtures.baseline` again. |

## Models and goldens

| Target | What it does |
|---|---|
| `test model` | Opt-in. Run the real `qwen3.5:latest` over the model-path corpus and write `model-run.md` in `out/`. It has no `-n`: one process loads the corpus once against one Ollama. `ARGS=--record-cassettes` saves the model input and output under `tests/cassettes/`. |
| `test golden` | Record the model cassettes again with the real local model, then write `tests/golden` again. The model suite can fail its accuracy gates; only the recordings count here. |

## Servers and tools

| Target | What it does |
|---|---|
| `app dash` | The local dashboard over `ocr-reader.db` in `out/`, on `http://127.0.0.1:8771`. |
| `server api` | The HTTP API with reload. It needs the `api` extra. `OCR_READER_CONFIG` names another config file. |
| `server mcp` | The MCP Inspector on the dev server. It needs the `mcp` extra. `OCR_READER_MCP_ROOTS=dir[:dir]` allows `file_path` inputs. |
| `dev meta` | Development metadata, for example `make dev meta ARGS="runs -n 10"`. With no `ARGS`, it lists the limits and access rules. |
| `server start`, `server stop`, `server restart`, `server status` | The local servers in the background: api on 8000, mcp on 8090, dash on 8771. The pids and logs are in the folder `run/` in `out/`. `SERVERS="api dash"` picks some. `server stop` sends SIGTERM, then SIGKILL after `GRACE` seconds. |
| `server status` (containers) | After the servers, `server status` runs `docker compose ps` when the Docker daemon runs. With no Docker, it prints nothing more and does not fail. |
| `server clean` | Stop the servers, then delete `out/`: the job folders, the run database, `events.jsonl` and `runs.jsonl`. |

## Container images

The image targets need Docker, so they stay outside `make check`. See [container.md](container.md).

| Target | What it does |
|---|---|
| `image build`, `image test` | Build the images and test them. |
| `image scan` | Fail on a fixable HIGH or CRITICAL finding. Write one SBOM for each image to `out/`. |
