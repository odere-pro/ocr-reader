.PHONY: app.help app.cli app.try app.parse app.inspect app.validate app.rebuild app.doctor app.recipes app.recipe app.recipe-test app.share-runs

IN ?= samples/statements
OUT ?= out
FILE ?= samples/csv/sample.csv
JOB ?= $(patsubst %/metadata.json,%,$(shell ls -t $(call home,$(OUT))/*/metadata.json 2>/dev/null | head -1))
CLI = uv run ocr-reader

home = $(patsubst ~%,$(HOME)%,$(1))
opt = $(if $($(1)),$(2) "$(call home,$($(1)))")
yes = $(filter 1 yes true,$($(1)))
no = $(filter 0 no false,$($(1)))
toggle = $(if $(call yes,$(1)),$(2),$(if $(call no,$(1)),$(3)))
given = $(filter command line environment,$(origin $(1)))
need = @test -e "$(call home,$($(1)))" || { echo "make app $(subst app.,,$@): $(1)=$($(1)) does not exist; $(2)"; exit 2; }

CONFIG_OPT = $(call opt,CONFIG,--config)
M1_OPT = $(call toggle,M1,--m1-32gb)
PARSE_OPTS_RAW = --out "$(call home,$(OUT))" $(CONFIG_OPT) $(if $(call given,MODEL),--model "$(MODEL)") \
  $(call opt,EXPECTED,--expected) $(call opt,EXPECTED_SUFFIX,--expected-suffix) \
  $(foreach d,$(DIALECT),--dialect "$(d)") $(call opt,PAGES,--pages) $(call opt,CURRENCY,--currency) \
  $(call opt,TIMEOUT,--timeout) $(call opt,FORMAT,--format) \
  $(call toggle,WIDE,--wide,--no-wide) $(call toggle,AGENTS,--agents,--no-agents) \
  $(call toggle,LEARN,--learn,--no-learn) $(call toggle,FORCE_OCR,--force-ocr,--no-force-ocr) \
  $(call toggle,CACHE,--use-cache,--no-cache) $(call toggle,SHARE_RUN,--share-run,--no-share-run) \
  $(if $(filter day,$(DATES)),--day-first,$(if $(filter month,$(DATES)),--month-first)) $(M1_OPT)
PARSE_OPTS = $(strip $(PARSE_OPTS_RAW))

app.help: ## The commands of this group, their parameters and examples
	@$(call group_help,app)
	@printf '%s\n' \
	  '' \
	  'Parameters (all optional; an unset parameter keeps the CLI default):' \
	  '  IN=<file or folder> (default samples/statements, ignored by git)   OUT=<dir> (default out)' \
	  '  FILE=<file> (default samples/csv/sample.csv)   JOB=<job dir> (default: newest in OUT)   ID=<recipe id>' \
	  '  CONFIG=<toml>   MODEL=<name>   EXPECTED=<truth.csv>   EXPECTED_SUFFIX=.truth.csv   DIALECT="a b"' \
	  '  PAGES=1-3,7   CURRENCY=SEK   TIMEOUT=<s>   FORMAT=table|json|csv   DATES=day|month' \
	  '  WIDE, AGENTS, LEARN, FORCE_OCR, CACHE, SHARE_RUN, M1 = 1 (on) or 0 (off)' \
	  '  DB=<sqlite> PORT=<port> (dash)   CMD=<command> (cli)   ARGS="<any other CLI option>"' \
	  '' \
	  'Examples:' \
	  '  make app parse' \
	  '  make app parse IN=~/bank/2024.pdf OUT=~/ocr-out CURRENCY=SEK PAGES=1-3' \
	  '  make app parse IN=~/bank LEARN=0 DATES=month' \
	  '  make app parse IN=~/bank/2024.pdf FORMAT=json > report.json' \
	  '  make app cli CMD=parse' \
	  '' \
	  'Exit code: 0 verified, 2 needs review, 1 failed.'

app.cli: ## Show the CLI help of CMD (default: every command)
	@$(CLI) $(CMD) --help

app.try: ## Check the setup, then parse a bundled sample against its truth file
	-@$(CLI) doctor $(CONFIG_OPT)
	$(CLI) parse samples/csv/sample.csv --out "$(call home,$(OUT))" --expected samples/csv/sample.standard.csv --no-learn $(CONFIG_OPT) $(ARGS)

app.parse: ## Parse IN (default samples/statements) into OUT (default out)
	$(call need,IN,put statements there or set IN=<file or folder>)
	$(CLI) parse "$(call home,$(IN))" $(PARSE_OPTS) $(ARGS)

app.inspect: ## Show what FILE is (type, bank, header, rows) with no model call
	$(call need,FILE,set FILE=<file>)
	$(CLI) inspect "$(call home,$(FILE))" --out "$(call home,$(OUT))" $(CONFIG_OPT) $(M1_OPT) $(ARGS)

app.validate: ## Check the CSV FILE with no model call
	$(call need,FILE,set FILE=<file>)
	$(CLI) validate "$(call home,$(FILE))" --out "$(call home,$(OUT))" $(CONFIG_OPT) $(call opt,CURRENCY,--currency) $(M1_OPT) $(ARGS)

app.rebuild: ## Rebuild JOB (default: the newest job in OUT) from its saved model output
	@test -n "$(JOB)" || { echo "make app rebuild: no job folder in $(OUT); run make app parse first or set JOB=<job dir>"; exit 2; }
	$(CLI) rebuild "$(call home,$(JOB))" --out "$(call home,$(OUT))" $(call opt,EXPECTED,--expected) $(CONFIG_OPT) $(ARGS)

app.doctor: ## Check the model server, the model build and the recipes
	$(CLI) doctor $(CONFIG_OPT) $(M1_OPT) $(ARGS)

app.recipes: ## List every recipe
	$(CLI) recipes list $(CONFIG_OPT) $(ARGS)

app.recipe: ## Print the recipe ID as TOML
	@test -n "$(ID)" || { echo "make app recipe: set ID=<recipe id> (see make app recipes)"; exit 2; }
	$(CLI) recipes show "$(ID)" $(CONFIG_OPT) $(ARGS)

app.recipe-test: ## Replay the regression sample of every recipe with no model
	$(CLI) recipes test $(CONFIG_OPT) $(ARGS)

app.share-runs: ## Show the earlier runs of OUT on the container dashboard
	$(CLI) share-runs --out "$(call home,$(OUT))" $(ARGS)
