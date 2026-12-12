.PHONY: kit-lint commit-lint ste-docs test-timing cov-gate image image-test image-scan setup format ci dash test-model test test-fast test-skills lint check typecheck qa qa-baseline golden-refresh dev-api dev-mcp meta start stop restart status clean

BASELINE := tests/fixtures.baseline
TEST_BUDGET ?= 60
PARALLEL := "not model and not timing"
CORE_COV_MIN ?= 90
ADAPTER_COV_MIN ?= 92
TAG ?= latest

# Install the package, every extra and the dev tools.
setup:
	uv sync --all-extras --dev

# Rewrite code to the ruff style and apply safe lint fixes.
format:
	uv run ruff format .
	uv run ruff check --fix .

# CI order: lint (includes pyright), typecheck, test. Stops at the first failure.
ci:
	$(MAKE) lint
	$(MAKE) typecheck
	$(MAKE) test

# Local dashboard over out/ocr-reader.db (http://127.0.0.1:8771).
dash:
	uv run ocr-reader dash

# Two coverage gates over the data of one pytest --cov run: core (domain, application) and
# adapters (adapters, security, wiring, entry module). Both always run; either under its minimum fails.
cov-gate:
	@rc=0; \
	uv run coverage report --include='src/domain/*,src/application/*' --fail-under=$(CORE_COV_MIN) || { echo "FAIL: core coverage (domain, application) under $(CORE_COV_MIN)%"; rc=1; }; \
	uv run coverage report --include='src/adapters/*,src/security.py,src/wiring.py,src/ocr_reader.py' --fail-under=$(ADAPTER_COV_MIN) || { echo "FAIL: adapter coverage (adapters, security, wiring) under $(ADAPTER_COV_MIN)%"; rc=1; }; \
	exit $$rc

# Wall-clock budgets, one test at a time and without coverage: beside the parallel suite they measure the
# other workers. A failure here is a real one or a machine busy with something else.
test-timing:
	uv run pytest -q -m timing

# The suite without the timing tests, then those. Prints elapsed seconds and fails above TEST_BUDGET. The qa target does not call this one.
test:
	@start=$$(date +%s); uv run pytest -n auto -m $(PARALLEL) --cov --cov-report=; rc=$$?; \
	[ $$rc -ne 0 ] || { $(MAKE) -s test-timing; rc=$$?; }; \
	el=$$(( $$(date +%s) - start )); echo "make test: $${el}s (budget $(TEST_BUDGET)s)"; \
	[ $$rc -eq 0 ] || exit $$rc; \
	$(MAKE) -s cov-gate || exit 1; \
	[ $$el -le $(TEST_BUDGET) ] || { echo "FAIL: suite over the $(TEST_BUDGET)s budget"; exit 1; }

# Fast loop: no coverage, stop on first failure, skip slow, timing and model tests.
test-fast:
	uv run pytest -n auto -x -m "not slow and not model and not timing"

# Skill script tests (.claude/skills/*/scripts/*_test.py). One skill: make test-skills SKILL=ocr-map
SKILL ?=
test-skills:
	uv run pytest -n auto -q -p no:cacheprovider .claude/skills/$(SKILL)

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run pyright

# agentic-dev-kit checks (devkit.toml): test rules, no code comments, writing style, PII scan, regulations.
# Every check runs and prints its last line, or its last 20 lines on a failure. The target fails if one failed.
KIT_CHECKS := devkit_lints.lint_tests devkit_lints.lint_code devkit_lints.lint_style devkit_lints.lint_general devkit_lints.lint_size devkit_lints.lint_links devkit_privacy.scan devkit_regcheck
kit-lint:
	@fail=0; for m in $(KIT_CHECKS); do \
	  args=""; [ $$m = devkit_regcheck ] && args="--app ocr-reader"; \
	  out=$$(uv run python -m $$m $$args 2>&1) && printf '%s\n' "$$out" | tail -1 || { printf '%s\n' "$$out" | tail -20; fail=1; }; \
	done; exit $$fail

# Commit messages: the kit shape lint, the kit STE lint, then the ocr-reader rules. Give RANGE=main..HEAD or FILE=msg.
OCR_COMMIT_LINT = uv run python .claude/skills/ocr-git-commit/scripts/commit_lint.py
commit-lint:
	@if [ -n "$(RANGE)" ]; then \
	  uv run python -m devkit_lints.commit_lint --range $(RANGE) && uv run python -m devkit_lints.ste_commit --range $(RANGE) && $(OCR_COMMIT_LINT) --range $(RANGE); \
	elif [ -n "$(FILE)" ]; then \
	  uv run python -m devkit_lints.commit_lint --file $(FILE) && uv run python -m devkit_lints.ste_check --commit-msg $(FILE) && $(OCR_COMMIT_LINT) --file $(FILE); \
	else echo "commit-lint: give RANGE=main..HEAD or FILE=tmp/commit-msg.txt" >&2; exit 2; fi

# Simplified Technical English check of the docs, one profile per kind of file. Terms come from docs/glossary.md.
STE = uv run python -m devkit_lints.ste_check --glossary docs/glossary.md
ste-docs:
	@fail=0; \
	$(STE) --profile readme README.md || fail=1; \
	$(STE) --profile agent-instruction AGENTS.md || fail=1; \
	for f in docs/*.md; do $(STE) --profile how-to-guide $$f || fail=1; done; \
	for f in docs/adr/0*.md; do $(STE) --profile adr $$f || fail=1; done; \
	exit $$fail

check: test lint

# pyright over the folders of [tool.pyright] in pyproject.toml.
typecheck:
	uv run pyright

# Item-level stability suite. Every step runs even if an earlier one fails;
# the target fails at the end if any step failed.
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

# Opt-in: real Ollama qwen3.5:latest over the model-path corpus (slow). Writes out/model-run.md.
# No -n: one process loads the corpus once against one Ollama.
# Add ARGS=--record-cassettes to save the model I/O under tests/cassettes/.
test-model:
	uv run pytest -m model -o addopts="" tests/e2e/test_model_e2e.py -v $(ARGS)

# One command: re-record model cassettes with the real local model (slow), then rewrite tests/golden.
# The model suite may fail its accuracy gates; only the recordings matter here.
golden-refresh:
	rm -rf tests/cassettes
	-uv run pytest -m model -o addopts="" tests/e2e/test_model_e2e.py -q --record-cassettes
	UPDATE_GOLDEN=1 uv run pytest tests/test_golden.py -q -o addopts=""
	uv run pytest tests/test_golden.py -q -o addopts=""

qa-baseline:
	uv run python .claude/skills/ocr-verify/scripts/qa_fixtures.py --write $(BASELINE)

# Dev HTTP API with reload (needs the api extra). OCR_READER_CONFIG=path/to/config.toml to change settings.
dev-api:
	uv run --extra api uvicorn --factory adapters.api.app:app_from_env --reload --host 127.0.0.1 --port 8000

# MCP Inspector on the dev server (needs the mcp extra). OCR_READER_MCP_ROOTS=dir[:dir] allows file_path inputs.
dev-mcp:
	uv run --extra mcp mcp dev src/adapters/mcp/server.py

# Development metadata: make meta ARGS="runs -n 10". Default lists the limits and access rules.
meta:
	uv run python .claude/skills/ocr-meta/scripts/meta.py $(or $(ARGS),limits)

# Local servers in the background (api :8000, mcp :8090, dash :8771). Pids and logs: out/run/.
# Pick some with SERVERS="api dash". stop sends SIGTERM, then SIGKILL after GRACE seconds.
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

# Stop the servers, then delete out/: job folders, the run database, events.jsonl and runs.jsonl.
clean: stop
	rm -rf out

# Container images (docs/container.md). They need Docker, so they stay outside `make check`.
image:
	docker build --target worker -t ocr-reader-worker:$(TAG) .
	docker build --target server -t ocr-reader-server:$(TAG) .
	docker build --target inspector -t ocr-reader-inspector:$(TAG) .

image-test: image
	OCR_READER_TAG=$(TAG) uv run pytest docker/image_test.py -q -p no:cacheprovider

# Fails on a fixable HIGH or CRITICAL finding; writes one SBOM per image to out/.
image-scan: image
	@mkdir -p out
	@for i in worker server inspector; do \
	  trivy image --quiet --scanners vuln,secret --ignore-unfixed --severity HIGH,CRITICAL --exit-code 1 ocr-reader-$$i:$(TAG) || exit 1; \
	  trivy image --quiet --format cyclonedx --output out/sbom-$$i.cdx.json ocr-reader-$$i:$(TAG) || exit 1; \
	done
