# Sections: build a lab or demo workspace from sections/NN-*/ (scripts/workspace.py).
#
# A workspace is a full copy of the repository at the start of a section (lab) or with a demo
# applied, in workspaces/ (git-ignored), with its own git history and a "start" tag. The .env
# file is never copied; commands run through scripts/workspace.py read it from this folder.

SECTION ?=
NAME ?=
WORKSPACE := $(PY) scripts/workspace.py

.PHONY: sections lab demo workspaces-clean

sections: ## List the sections, their labs and their demos
	$(WORKSPACE) list

lab: ## Build the lab workspace for a section: make lab SECTION=01
	@test -n "$(SECTION)" || { echo "usage: make lab SECTION=01"; exit 2; }
	$(WORKSPACE) lab $(SECTION)

demo: ## Build and run a demo: make demo SECTION=01 NAME=naive-deduction
	@test -n "$(SECTION)" -a -n "$(NAME)" || { echo "usage: make demo SECTION=01 NAME=naive-deduction"; exit 2; }
	$(WORKSPACE) demo $(SECTION) $(NAME)

workspaces-clean: ## Delete every workspace under workspaces/
	$(WORKSPACE) clean
