.PHONY: dev.ui test.ui dev.site dev.site-data dev.site-build test.site test.site-e2e lint.kit lint.structure lint.code lint.context lint.layers lint.tests dev.commit-lint lint.ste test.timing test.cov image.build image.up image.down image.test image.scan dev.setup dev.format dev.ci app.dash test.model test.all test.run test.fast test.skills lint.all check lint.types test.qa test.qa-baseline test.golden server.api server.mcp dev.meta server.start server.stop server.restart server.status server.clean test.changed dev.verify dev.slice dev.land

BASELINE := tests/fixtures.baseline
TEST_CPU_BUDGET ?= 360
TEST_WALL_CEILING ?= 300
PARALLEL := "not model and not timing"
CORE_COV_MIN ?= 90
ADAPTER_COV_MIN ?= 92
TAG ?= latest
BASE ?= main
VERIFY_SCRIPTS := .claude/skills/ocr-verify/scripts
SELECT_TESTS = uv run python $(VERIFY_SCRIPTS)/select_tests.py --base $(BASE)

include mk/help.mk
include mk/run.mk

dev.setup: ## Install the package, every extra and the dev tools
	uv sync --all-extras --dev

dev.format: ## Run ruff format and the safe ruff fixes
	uv run ruff format .
	uv run ruff check --fix .

dev.ui: ## Install the dashboard UI packages and build its files into static/ (needs Node)
	npm --prefix dashboard-ui ci --ignore-scripts --no-audit --no-fund
	npm --prefix dashboard-ui run build

dev.site: ## Preview the public site with reload (needs Node)
	@[ -d site/node_modules ] || npm --prefix site ci --ignore-scripts --no-audit --no-fund
	npm --prefix site run dev

dev.site-data: ## Write the facts of the code for the public site into site/data
	uv run python site/export/site_export.py

dev.site-build: ## Install the site packages, build the public site and check its links (needs Node)
	npm --prefix site ci --ignore-scripts --no-audit --no-fund
	npm --prefix site run build

dev.ci: ## Run lint, typecheck and test; stop at the first failure
	$(MAKE) lint.all
	$(MAKE) lint.types
	$(MAKE) test.all

app.dash: ## Start the local dashboard over the run database (DB=, PORT=)
	uv run ocr-reader dash $(call opt,DB,--db) $(call opt,PORT,--port) $(CONFIG_OPT) $(ARGS)

test.cov: ## Check the core and the adapter coverage gates
	@rc=0; \
	uv run coverage report --include='src/domain/*,src/application/*' --fail-under=$(CORE_COV_MIN) || { echo "FAIL: core coverage (domain, application) under $(CORE_COV_MIN)%"; rc=1; }; \
	uv run coverage report --include='src/adapters/*,src/ops/*,src/security.py,src/wiring.py,src/ocr_reader.py' --fail-under=$(ADAPTER_COV_MIN) || { echo "FAIL: adapter coverage (adapters, ops, security, wiring) under $(ADAPTER_COV_MIN)%"; rc=1; }; \
	exit $$rc

test.timing: ## Run the wall-clock budget tests alone
	uv run pytest -q -m timing

test.all: ## Run the suite in a CPU budget, then the coverage gates
	@uv run python -m devkit_lints.time_budget --label "make test all" \
	  --cpu $(TEST_CPU_BUDGET) --wall $(TEST_WALL_CEILING) -- $(MAKE) -s test.run
	@$(MAKE) -s test.cov

test.run: ## Run the suite, then the timing tests, with no budget
	@uv run pytest -n auto -m $(PARALLEL) --cov --cov-report=
	@$(MAKE) -s test.timing

test.fast: ## Run the last failures first; stop at the first failure; skip slow, timing and model tests
	uv run pytest -n auto -x --lf --ff -m "not slow and not model and not timing"

test.changed: ## Run the tests that the change since BASE (default main) reaches
	@t=$$($(SELECT_TESTS)) || exit $$?; \
	if [ -z "$$t" ]; then echo "make test changed: no test reached"; else uv run pytest -n auto -q -m $(PARALLEL) $$t; fi

dev.verify: ## Run ruff on the changed Python files, then make test changed
	@p=$$($(SELECT_TESTS) --kind python) || exit $$?; \
	if [ -n "$$p" ]; then uv run ruff check $$p && uv run ruff format --check $$p || exit 1; fi
	@$(MAKE) -s test.changed BASE=$(BASE)

dev.slice: ## Fail when one commit since BASE adds over 300 production lines in src/ (REPORT=1 prints only)
	@uv run python $(VERIFY_SCRIPTS)/slices.py --base $(BASE) $(if $(REPORT),--report)

dev.land: ## Run make check, then fast-forward main to this branch (no push)
	@b=$$(git branch --show-current); \
	[ -n "$$b" ] && [ "$$b" != main ] || { echo "make dev land: check out a branch other than main" >&2; exit 2; }; \
	git diff --quiet HEAD || { echo "make dev land: commit or drop the open changes first" >&2; exit 2; }
	@$(MAKE) check
	@b=$$(git branch --show-current); \
	wt=$$(git worktree list --porcelain | awk '/^worktree /{sub(/^worktree /, ""); w=$$0} /^branch refs\/heads\/main$$/{print w}'); \
	if [ -n "$$wt" ]; then git -C "$$wt" merge --ff-only "$$b"; else git fetch -q . "$$b:main"; fi; \
	echo "make dev land: main is at $$(git rev-parse --short main)"

test.ui: ## Check the types and run the tests of the dashboard UI (needs Node)
	@[ -d dashboard-ui/node_modules ] || npm --prefix dashboard-ui ci --ignore-scripts
	npm --prefix dashboard-ui run check
	npm --prefix dashboard-ui test

test.site: ## Check the types and run the tests of the public site (needs Node)
	@[ -d site/node_modules ] || npm --prefix site ci --ignore-scripts
	npm --prefix site run check
	npm --prefix site test

test.site-e2e: ## Test the built public site in a browser (needs Node and make dev site-build)
	npm --prefix site run e2e

SKILL ?=
test.skills: ## Run the skill script tests (SKILL=name for one skill)
	uv run pytest -n auto -q -p no:cacheprovider .claude/skills/$(SKILL)

lint.all: ## Run ruff check, ruff format --check and pyright
	uv run ruff check .
	uv run ruff format --check .
	uv run pyright

KIT_CHECKS := devkit_lints.lint_tests devkit_lints.lint_code devkit_lints.lint_style devkit_lints.lint_general devkit_lints.lint_size devkit_lints.lint_links devkit_lints.lint_structure devkit_lints.lint_drift devkit_privacy.scan devkit_regcheck
lint.kit: ## Run each agentic-dev-kit check in KIT_CHECKS
	@fail=0; for m in $(KIT_CHECKS); do \
	  args=""; [ $$m = devkit_regcheck ] && args="--app ocr-reader"; \
	  out=$$(uv run python -m $$m $$args 2>&1) && printf '%s\n' "$$out" | tail -1 || { printf '%s\n' "$$out" | tail -20; fail=1; }; \
	done; exit $$fail

lint.structure: ## Check the feature folders: AGENTS.md, TODO.md and tests
	uv run python -m devkit_lints.lint_structure

lint.code: ## Check that the Python code has no comments and no docstrings
	uv run python -m devkit_lints.lint_code

lint.layers: ## Check the import contracts in pyproject.toml
	uv run lint-imports

lint.tests: ## Check the tests for sleeps, skips and other weak patterns
	uv run python -m devkit_lints.lint_tests

CONTEXT_DOCS = git ls-files '*.md' ':!tests/cassettes' ':!tests/fixtures/eval/cassettes'
lint.context: ## Check the front matter, the folder docs and the context layers
	uv run python -m devkit_context check
	uv run python -m devkit_context validate $$($(CONTEXT_DOCS))

OCR_COMMIT_LINT = uv run python .claude/skills/ocr-git-commit/scripts/commit_lint.py
dev.commit-lint: ## Lint commit messages (RANGE=main..HEAD or FILE=msg)
	@if [ -n "$(RANGE)" ]; then \
	  uv run python -m devkit_lints.commit_lint --range $(RANGE) && uv run python -m devkit_lints.ste_commit --range $(RANGE) && $(OCR_COMMIT_LINT) --range $(RANGE); \
	elif [ -n "$(FILE)" ]; then \
	  uv run python -m devkit_lints.commit_lint --file $(FILE) && uv run python -m devkit_lints.ste_check --commit-msg $(FILE) && $(OCR_COMMIT_LINT) --file $(FILE); \
	else echo "make dev commit-lint: give RANGE=main..HEAD or FILE=tmp/commit-msg.txt" >&2; exit 2; fi

STE = uv run python -m devkit_lints.ste_check --glossary docs/glossary.md
lint.ste: ## Check the docs for Simplified Technical English
	@fail=0; \
	$(STE) --profile readme README.md || fail=1; \
	$(STE) --profile agent-instruction AGENTS.md || fail=1; \
	for f in docs/*.md; do $(STE) --profile how-to-guide $$f || fail=1; done; \
	for f in docs/adr/0*.md; do $(STE) --profile adr $$f || fail=1; done; \
	exit $$fail

check: test.all lint.all lint.structure lint.code lint.context lint.layers lint.tests ## The gate before each commit: test, lint and the five lints

lint.types: ## Run pyright
	uv run pyright

test.qa: ## Run the item-level stability suite
	@fail=0; t=$$(mktemp -d); export COVERAGE_FILE=$$t/.coverage; \
	run() { name="$$1"; shift; if "$$@" > $$t/log 2>&1; then echo "PASS $$name"; else echo "FAIL $$name"; tail -40 $$t/log; fail=1; fi; }; \
	run "pytest run 1" uv run pytest -n auto -m $(PARALLEL) --cov --cov-report= -q; \
	run "coverage gates" $(MAKE) -s test.cov; \
	run "pytest run 2" uv run pytest -n auto -m $(PARALLEL) -q; \
	run "timing" $(MAKE) -s test.timing; \
	run "ruff check" uv run ruff check .; \
	run "ruff format" uv run ruff format --check .; \
	run "typecheck" $(MAKE) -s lint.types; \
	run "fixtures vs truth (tests/corpus)" uv run python .claude/skills/ocr-verify/scripts/qa_fixtures.py --dir tests/corpus --baseline $(BASELINE); \
	if [ -d samples/formats ]; then run "fixtures vs truth (samples/formats, extra)" uv run python .claude/skills/ocr-verify/scripts/qa_fixtures.py --dir samples/formats; fi; \
	run "doctor" uv run ocr-reader doctor; \
	rm -rf $$t; \
	echo "--- git status"; git status --short; \
	exit $$fail

test.model: ## Run the real-model tests (opt-in, needs Ollama)
	uv run pytest -m model -o addopts="" tests/e2e/test_model_e2e.py -v $(ARGS)

test.golden: ## Record the model cassettes and the golden files again
	rm -rf tests/cassettes
	-uv run pytest -m model -o addopts="" tests/e2e/test_model_e2e.py -q --record-cassettes
	UPDATE_GOLDEN=1 uv run pytest tests/test_golden.py -q -o addopts=""
	uv run pytest tests/test_golden.py -q -o addopts=""

test.qa-baseline: ## Write the fixture baseline again
	uv run python .claude/skills/ocr-verify/scripts/qa_fixtures.py --write $(BASELINE)

server.api: ## Start the HTTP API with reload
	uv run --extra api uvicorn --factory adapters.api.app:app_from_env --reload --host 127.0.0.1 --port 8000

server.mcp: ## Start the MCP Inspector on the dev server
	uv run --extra mcp mcp dev src/adapters/mcp/server.py

dev.meta: ## Query the development metadata (ARGS=..., default limits)
	uv run python .claude/skills/ocr-meta/scripts/meta.py $(or $(ARGS),limits)

SERVERS ?=
GRACE ?= 10

server.start: ## Start the api, mcp and dash servers in the background
	uv run --all-extras ocr-reader servers start $(SERVERS)

server.stop: ## Stop the background servers (SIGTERM, then SIGKILL)
	uv run ocr-reader servers stop --grace $(GRACE) $(SERVERS)

server.restart: ## Stop, then start the background servers
	uv run --all-extras ocr-reader servers restart $(SERVERS)

server.status: ## Show the background servers, and the containers when Docker runs
	uv run ocr-reader servers status $(SERVERS)
	@if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then \
	  OCR_READER_TAG=$(TAG) docker compose ps || true; fi

server.clean: server.stop ## Stop the servers, then delete out/
	rm -rf out

image.build: ## Build the four container images
	docker build --target worker -t ocr-reader-worker:$(TAG) .
	docker build --target core -t ocr-reader-core:$(TAG) .
	docker build --target sidecar -t ocr-reader-sidecar:$(TAG) .
	docker build --target inspector -t ocr-reader-inspector:$(TAG) .

image.up: ## Start the containers with docker compose
	OCR_READER_TAG=$(TAG) docker compose up -d --wait

image.down: ## Stop the containers of every compose profile
	OCR_READER_TAG=$(TAG) docker compose --profile dev --profile eval down

image.test: image.build ## Build the images, then test them
	OCR_READER_TAG=$(TAG) uv run pytest docker/image_test.py -q -p no:cacheprovider

image.scan: image.build ## Build the images, scan them and write one SBOM for each
	@mkdir -p out
	@for i in worker core sidecar inspector; do \
	  trivy image --quiet --scanners vuln,secret --ignore-unfixed --severity HIGH,CRITICAL --exit-code 1 ocr-reader-$$i:$(TAG) || exit 1; \
	  trivy image --quiet --format cyclonedx --output out/sbom-$$i.cdx.json ocr-reader-$$i:$(TAG) || exit 1; \
	done

.PHONY: eval.run eval.record eval.compare eval.labels eval.hash eval.freeze eval.fixtures

MODEL ?= qwen3.5:latest
MODELS ?= qwen3.5:latest
RUNS ?= 5
EVAL_RUN = EVAL_COMMIT=$$(git rev-parse --short HEAD) PYTHONPATH=eval uv run python -m devkit_evals.run --app . \
  --task evaltask.task:run_parse --scorer evaltask.scorer:score --notes evaltask.notes:app_notes --runs $(RUNS)
EVAL_MARK = PYTHONPATH=eval uv run python -m evaltask.stats
EVAL_ROUTE = $(if $(filter replay,$(1)),replay,$(if $(filter openrouter/%,$(1)),openrouter,ollama))

eval.run: ## Run the eval set on MODEL (replay needs no model server)
	@rc=0; $(EVAL_RUN) --model $(MODEL) --route $(call EVAL_ROUTE,$(MODEL)) $(if $(filter replay,$(MODEL)),,--warm-up) || rc=$$?; \
	$(EVAL_MARK) eval/RESULTS.md; uv run python -m devkit_context restore eval/RESULTS.md; exit $$rc

eval.record: ## Record the cassettes of the model cases with MODEL (real model, no eval result)
	EVAL_COMMIT=$$(git rev-parse --short HEAD) PYTHONPATH=eval uv run python -m evaltask.record_run --model $(MODEL) $(ARGS)

eval.compare: ## Run the eval set on each model of MODELS
	@rc=0; for m in $(MODELS); do \
	  slug=$$(printf '%s' "$$m" | tr -c 'A-Za-z0-9.\n' '-'); \
	  route=ollama; [ "$$m" = replay ] && route=replay; \
	  [ "$${m#openrouter/}" != "$$m" ] && route=openrouter; \
	  $(EVAL_RUN) --model "$$m" --route $$route $$([ "$$m" = replay ] || echo --warm-up) || rc=1; \
	  $(EVAL_MARK) eval/RESULTS.md; mkdir -p "eval/compare/$$slug"; cp eval/RESULTS.md eval/calls.jsonl "eval/compare/$$slug/"; \
	  uv run python -m devkit_context stamp --description "The generated eval results of one model." \
	    --tags generated,eval "eval/compare/$$slug/RESULTS.md"; \
	done; uv run python -m devkit_context restore eval/RESULTS.md; exit $$rc

eval.labels: ## Check the eval labels
	uv run python -m devkit_evals.labels check --app .

eval.hash: ## Check that the held-out eval cases and their files did not change
	@uv run python -c "from pathlib import Path; from devkit_evals.cases import held_out_digest, load_cases; \
	f = Path('eval/test.sha256').read_text(encoding='utf-8').strip(); \
	d = held_out_digest(load_cases(Path('eval')).cases); \
	print('eval/test.sha256: OK' if d == f else 'eval/test.sha256: FAILED ' + d); raise SystemExit(d != f)"
	@PYTHONPATH=eval uv run python -m evaltask.split check

eval.freeze: ## Write the digest of the held-out eval files again; the owner runs it
	PYTHONPATH=eval uv run python -m evaltask.split freeze

eval.fixtures: ## Write the synthetic eval fixtures and scans again
	PYTHONPATH=eval uv run python -m evaltask.synthetic
	PYTHONPATH=eval uv run python -m evaltask.scan_render
