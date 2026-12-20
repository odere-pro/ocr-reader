.PHONY: kit-lint lint-structure lint-code lint-context lint-layers commit-lint ste-docs test-timing cov-gate image up down image-test image-scan setup format ci dash test-model test test-run test-fast test-skills lint check typecheck qa qa-baseline golden-refresh dev-api dev-mcp meta start stop restart status clean

BASELINE := tests/fixtures.baseline
TEST_CPU_BUDGET ?= 360
TEST_WALL_CEILING ?= 300
PARALLEL := "not model and not timing"
CORE_COV_MIN ?= 90
ADAPTER_COV_MIN ?= 92
TAG ?= latest

setup:
	uv sync --all-extras --dev

format:
	uv run ruff format .
	uv run ruff check --fix .

ci:
	$(MAKE) lint
	$(MAKE) typecheck
	$(MAKE) test

dash:
	uv run ocr-reader dash

cov-gate:
	@rc=0; \
	uv run coverage report --include='src/domain/*,src/application/*' --fail-under=$(CORE_COV_MIN) || { echo "FAIL: core coverage (domain, application) under $(CORE_COV_MIN)%"; rc=1; }; \
	uv run coverage report --include='src/adapters/*,src/ops/*,src/security.py,src/wiring.py,src/ocr_reader.py' --fail-under=$(ADAPTER_COV_MIN) || { echo "FAIL: adapter coverage (adapters, ops, security, wiring) under $(ADAPTER_COV_MIN)%"; rc=1; }; \
	exit $$rc

test-timing:
	uv run pytest -q -m timing

test:
	@uv run python -m devkit_lints.time_budget --label "make test" \
	  --cpu $(TEST_CPU_BUDGET) --wall $(TEST_WALL_CEILING) -- $(MAKE) -s test-run
	@$(MAKE) -s cov-gate

test-run:
	@uv run pytest -n auto -m $(PARALLEL) --cov --cov-report=
	@$(MAKE) -s test-timing

test-fast:
	uv run pytest -n auto -x -m "not slow and not model and not timing"

SKILL ?=
test-skills:
	uv run pytest -n auto -q -p no:cacheprovider .claude/skills/$(SKILL)

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run pyright

KIT_CHECKS := devkit_lints.lint_tests devkit_lints.lint_code devkit_lints.lint_style devkit_lints.lint_general devkit_lints.lint_size devkit_lints.lint_links devkit_lints.lint_structure devkit_lints.lint_drift devkit_privacy.scan devkit_regcheck
kit-lint:
	@fail=0; for m in $(KIT_CHECKS); do \
	  args=""; [ $$m = devkit_regcheck ] && args="--app ocr-reader"; \
	  out=$$(uv run python -m $$m $$args 2>&1) && printf '%s\n' "$$out" | tail -1 || { printf '%s\n' "$$out" | tail -20; fail=1; }; \
	done; exit $$fail

lint-structure:
	uv run python -m devkit_lints.lint_structure

lint-code:
	uv run python -m devkit_lints.lint_code

lint-layers:
	uv run lint-imports

CONTEXT_DOCS = git ls-files '*.md' ':!tests/cassettes'
lint-context:
	uv run python -m devkit_context check
	uv run python -m devkit_context validate $$($(CONTEXT_DOCS))

OCR_COMMIT_LINT = uv run python .claude/skills/ocr-git-commit/scripts/commit_lint.py
commit-lint:
	@if [ -n "$(RANGE)" ]; then \
	  uv run python -m devkit_lints.commit_lint --range $(RANGE) && uv run python -m devkit_lints.ste_commit --range $(RANGE) && $(OCR_COMMIT_LINT) --range $(RANGE); \
	elif [ -n "$(FILE)" ]; then \
	  uv run python -m devkit_lints.commit_lint --file $(FILE) && uv run python -m devkit_lints.ste_check --commit-msg $(FILE) && $(OCR_COMMIT_LINT) --file $(FILE); \
	else echo "commit-lint: give RANGE=main..HEAD or FILE=tmp/commit-msg.txt" >&2; exit 2; fi

STE = uv run python -m devkit_lints.ste_check --glossary docs/glossary.md
ste-docs:
	@fail=0; \
	$(STE) --profile readme README.md || fail=1; \
	$(STE) --profile agent-instruction AGENTS.md || fail=1; \
	for f in docs/*.md; do $(STE) --profile how-to-guide $$f || fail=1; done; \
	for f in docs/adr/0*.md; do $(STE) --profile adr $$f || fail=1; done; \
	exit $$fail

check: test lint lint-structure lint-code lint-context lint-layers

typecheck:
	uv run pyright

qa:
	@fail=0; t=$$(mktemp -d); export COVERAGE_FILE=$$t/.coverage; \
	run() { name="$$1"; shift; if "$$@" > $$t/log 2>&1; then echo "PASS $$name"; else echo "FAIL $$name"; tail -40 $$t/log; fail=1; fi; }; \
	run "pytest run 1" uv run pytest -n auto -m $(PARALLEL) --cov --cov-report= -q; \
	run "coverage gates" $(MAKE) -s cov-gate; \
	run "pytest run 2" uv run pytest -n auto -m $(PARALLEL) -q; \
	run "timing" $(MAKE) -s test-timing; \
	run "ruff check" uv run ruff check .; \
	run "ruff format" uv run ruff format --check .; \
	run "typecheck" $(MAKE) -s typecheck; \
	run "fixtures vs truth (tests/corpus)" uv run python .claude/skills/ocr-verify/scripts/qa_fixtures.py --dir tests/corpus --baseline $(BASELINE); \
	if [ -d samples/formats ]; then run "fixtures vs truth (samples/formats, extra)" uv run python .claude/skills/ocr-verify/scripts/qa_fixtures.py --dir samples/formats; fi; \
	run "doctor" uv run ocr-reader doctor; \
	rm -rf $$t; \
	echo "--- git status"; git status --short; \
	exit $$fail

test-model:
	uv run pytest -m model -o addopts="" tests/e2e/test_model_e2e.py -v $(ARGS)

golden-refresh:
	rm -rf tests/cassettes
	-uv run pytest -m model -o addopts="" tests/e2e/test_model_e2e.py -q --record-cassettes
	UPDATE_GOLDEN=1 uv run pytest tests/test_golden.py -q -o addopts=""
	uv run pytest tests/test_golden.py -q -o addopts=""

qa-baseline:
	uv run python .claude/skills/ocr-verify/scripts/qa_fixtures.py --write $(BASELINE)

dev-api:
	uv run --extra api uvicorn --factory adapters.api.app:app_from_env --reload --host 127.0.0.1 --port 8000

dev-mcp:
	uv run --extra mcp mcp dev src/adapters/mcp/server.py

meta:
	uv run python .claude/skills/ocr-meta/scripts/meta.py $(or $(ARGS),limits)

SERVERS ?=
GRACE ?= 10

start:
	uv run --all-extras ocr-reader servers start $(SERVERS)

stop:
	uv run ocr-reader servers stop --grace $(GRACE) $(SERVERS)

restart:
	uv run --all-extras ocr-reader servers restart $(SERVERS)

status:
	uv run ocr-reader servers status $(SERVERS)

clean: stop
	rm -rf out

image:
	docker build --target worker -t ocr-reader-worker:$(TAG) .
	docker build --target core -t ocr-reader-core:$(TAG) .
	docker build --target sidecar -t ocr-reader-sidecar:$(TAG) .
	docker build --target inspector -t ocr-reader-inspector:$(TAG) .

up:
	OCR_READER_TAG=$(TAG) docker compose up -d --wait

down:
	OCR_READER_TAG=$(TAG) docker compose --profile dev --profile eval down

image-test: image
	OCR_READER_TAG=$(TAG) uv run pytest docker/image_test.py -q -p no:cacheprovider

image-scan: image
	@mkdir -p out
	@for i in worker core sidecar inspector; do \
	  trivy image --quiet --scanners vuln,secret --ignore-unfixed --severity HIGH,CRITICAL --exit-code 1 ocr-reader-$$i:$(TAG) || exit 1; \
	  trivy image --quiet --format cyclonedx --output out/sbom-$$i.cdx.json ocr-reader-$$i:$(TAG) || exit 1; \
	done

.PHONY: eval eval-compare label-check test-hash fixtures-eval

MODEL ?= qwen3.5:latest
MODELS ?= qwen3.5:latest
RUNS ?= 5
EVAL_RUN = EVAL_COMMIT=$$(git rev-parse --short HEAD) PYTHONPATH=eval uv run python -m devkit_evals.run --app . \
  --task evaltask.task:run_parse --scorer evaltask.scorer:score --notes evaltask.notes:app_notes --runs $(RUNS)
EVAL_ROUTE = $(if $(filter replay,$(1)),replay,ollama)

eval:
	@rc=0; $(EVAL_RUN) --model $(MODEL) --route $(call EVAL_ROUTE,$(MODEL)) $(if $(filter replay,$(MODEL)),,--warm-up) || rc=$$?; \
	uv run python -m devkit_context restore eval/RESULTS.md; exit $$rc

eval-compare:
	@rc=0; for m in $(MODELS); do \
	  slug=$$(printf '%s' "$$m" | tr -c 'A-Za-z0-9.\n' '-'); \
	  route=$$([ "$$m" = replay ] && echo replay || echo ollama); \
	  $(EVAL_RUN) --model "$$m" --route $$route || rc=1; \
	  mkdir -p "eval/compare/$$slug"; cp eval/RESULTS.md eval/calls.jsonl "eval/compare/$$slug/"; \
	  uv run python -m devkit_context stamp --description "The generated eval results of one model." \
	    --tags generated,eval "eval/compare/$$slug/RESULTS.md"; \
	done; uv run python -m devkit_context restore eval/RESULTS.md; exit $$rc

label-check:
	uv run python -m devkit_evals.labels check --app .

test-hash:
	@uv run python -c "from pathlib import Path; from devkit_evals.cases import held_out_digest, load_cases; \
	f = Path('eval/test.sha256').read_text(encoding='utf-8').strip(); \
	d = held_out_digest(load_cases(Path('eval')).cases); \
	print('eval/test.sha256: OK' if d == f else 'eval/test.sha256: FAILED ' + d); raise SystemExit(d != f)"

fixtures-eval:
	PYTHONPATH=eval uv run python -m evaltask.synthetic
