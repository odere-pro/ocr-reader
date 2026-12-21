.PHONY: run-help cli-help try parse inspect validate rebuild doctor recipes recipe-show recipe-test share-runs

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
need = @test -e "$(call home,$($(1)))" || { echo "make $@: $(1)=$($(1)) does not exist; $(2)"; exit 2; }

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

run-help: ## Show the run targets, their parameters and examples
	@printf '%s\n' \
	  'Run the app (every parameter is optional; unset means the CLI default):' \
	  '  make try                      check the setup, then parse a bundled sample' \
	  '  make parse                    parse every file in IN (default samples/statements, ignored by git)' \
	  '  make inspect | validate       look at FILE with no model (default samples/csv/sample.csv)' \
	  '  make rebuild                  rebuild JOB from its saved model output (default: newest job in OUT)' \
	  '  make doctor                   check the model server, the model build and the recipes' \
	  '  make recipes | recipe-test    list the recipes | replay their samples' \
	  '  make recipe-show ID=<id>      print one recipe' \
	  '  make share-runs | dash        show the runs on the container | local dashboard' \
	  '  make cli-help [CMD=parse]     the full CLI help of one command' \
	  '' \
	  'Parameters:' \
	  '  IN=<file or folder>   OUT=<dir> (default out)   FILE=<file>   JOB=<job dir>   ID=<recipe id>' \
	  '  CONFIG=<toml>   MODEL=<name>   EXPECTED=<truth.csv>   EXPECTED_SUFFIX=.truth.csv   DIALECT="a b"' \
	  '  PAGES=1-3,7   CURRENCY=SEK   TIMEOUT=<s>   FORMAT=table|json|csv   DATES=day|month' \
	  '  WIDE, AGENTS, LEARN, FORCE_OCR, CACHE, SHARE_RUN, M1 = 1 (on) or 0 (off)' \
	  '  DB=<sqlite> PORT=<port> (dash)   ARGS="<any other CLI option>"' \
	  '' \
	  'Examples:' \
	  '  make parse' \
	  '  make parse IN=~/bank/2024.pdf OUT=~/ocr-out CURRENCY=SEK PAGES=1-3' \
	  '  make parse IN=~/bank FORMAT=table LEARN=0 DATES=month' \
	  '  make parse IN=~/bank/2024.pdf FORMAT=json > report.json' \
	  '' \
	  'Exit code: 0 verified, 2 needs review, 1 failed.'

cli-help: ## Show the CLI help of CMD (default: every command)
	@$(CLI) $(CMD) --help

try: ## Check the setup, then parse a bundled sample against its truth file
	-@$(CLI) doctor $(CONFIG_OPT)
	$(CLI) parse samples/csv/sample.csv --out "$(call home,$(OUT))" --expected samples/csv/sample.standard.csv --no-learn $(CONFIG_OPT) $(ARGS)

parse: ## Parse IN (default samples/statements) into OUT (default out)
	$(call need,IN,put statements there or set IN=<file or folder>)
	$(CLI) parse "$(call home,$(IN))" $(PARSE_OPTS) $(ARGS)

inspect: ## Show what FILE is (type, bank, header, rows) with no model call
	$(call need,FILE,set FILE=<file>)
	$(CLI) inspect "$(call home,$(FILE))" --out "$(call home,$(OUT))" $(CONFIG_OPT) $(M1_OPT) $(ARGS)

validate: ## Check the CSV FILE with no model call
	$(call need,FILE,set FILE=<file>)
	$(CLI) validate "$(call home,$(FILE))" --out "$(call home,$(OUT))" $(CONFIG_OPT) $(call opt,CURRENCY,--currency) $(M1_OPT) $(ARGS)

rebuild: ## Rebuild JOB (default: the newest job in OUT) from its saved model output
	@test -n "$(JOB)" || { echo "make rebuild: no job folder in $(OUT); run make parse first or set JOB=<job dir>"; exit 2; }
	$(CLI) rebuild "$(call home,$(JOB))" --out "$(call home,$(OUT))" $(call opt,EXPECTED,--expected) $(CONFIG_OPT) $(ARGS)

doctor: ## Check the model server, the model build and the recipes
	$(CLI) doctor $(CONFIG_OPT) $(M1_OPT) $(ARGS)

recipes: ## List every recipe
	$(CLI) recipes list $(CONFIG_OPT) $(ARGS)

recipe-show: ## Print the recipe ID as TOML
	@test -n "$(ID)" || { echo "make recipe-show: set ID=<recipe id> (see make recipes)"; exit 2; }
	$(CLI) recipes show "$(ID)" $(CONFIG_OPT) $(ARGS)

recipe-test: ## Replay the regression sample of every recipe with no model
	$(CLI) recipes test $(CONFIG_OPT) $(ARGS)

share-runs: ## Show the earlier runs of OUT on the container dashboard
	$(CLI) share-runs --out "$(call home,$(OUT))" $(ARGS)
