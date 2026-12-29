GROUPS := app server dev test lint eval image

TITLE_app := Run the app on files
CMDS_app := try parse inspect validate rebuild doctor recipes recipe recipe-test share-runs dash cli

TITLE_server := Run the servers in the background
CMDS_server := start stop restart status clean api mcp

TITLE_dev := Set up and land a change
CMDS_dev := setup format ui site site-data site-build ci verify slice land commit-lint meta

TITLE_test := Run the tests
CMDS_test := all run fast changed timing cov skills ui site site-e2e model qa qa-baseline golden

TITLE_lint := Run the lints
CMDS_lint := all types kit structure code layers tests context ste

TITLE_eval := Run the evals
CMDS_eval := run record compare labels hash freeze fixtures

TITLE_image := Build and run the containers
CMDS_image := build test scan up down

help_line = grep -hE "^$(1)\.$(2):[^=]*\#\# " $(MAKEFILE_LIST) | sed 's/^[^\#]*\#\# //'
group_help = printf '%s\n\n%s\n' 'Usage: make $(1) <command> [PARAMETER=value ...]' '$(TITLE_$(1)):'; \
  for c in $(CMDS_$(1)); do printf '  %-12s %s\n' "$$c" "$$($(call help_line,$(1),$$c))"; done

FIRST := $(firstword $(MAKECMDGOALS))

ifneq ($(filter $(FIRST),$(GROUPS)),)
COMMAND := $(or $(word 2,$(MAKECMDGOALS)),help)
REST := $(wordlist 2,$(words $(MAKECMDGOALS)),$(MAKECMDGOALS))

.PHONY: $(FIRST) $(REST)
ifneq ($(filter $(COMMAND),$(CMDS_$(FIRST)) help),)
$(FIRST): $(FIRST).$(COMMAND) ; @:
else
$(FIRST):
	@echo "make $(FIRST): no command '$(COMMAND)'; see make $(FIRST) help"; exit 2
endif

$(REST): ; @:
else
.PHONY: help
help: ## List the groups and their commands
	@printf '%s\n' 'Usage: make <group> <command> [PARAMETER=value ...]' \
	  '       make <group> help      the commands of one group' \
	  '       make check             the gate before each commit' '' 'Groups:'
	@$(foreach g,$(GROUPS),printf '  %-7s %-36s %s\n' '$(g)' '$(TITLE_$(g))' '$(CMDS_$(g))';)
	@printf '\n%s\n' 'Start with: make app try, then make app parse IN=<file or folder>.'
endif

define GROUP_HELP_RULE
.PHONY: $(1).help
$(1).help: ## The commands of this group
	@$$(call group_help,$(1))
endef
$(foreach g,$(filter-out app,$(GROUPS)),$(eval $(call GROUP_HELP_RULE,$(g))))

.DEFAULT:
	@echo "make: no target '$@'. Commands are in groups: make help"; exit 2
