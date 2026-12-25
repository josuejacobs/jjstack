PYTHON ?= python3
TARGET ?=
TARGET_FLAG = $(if $(TARGET),--target $(TARGET),)

.PHONY: help list validate validate-agy validate-claude generate check install new-skill new-agent test

help:
	@echo "Available targets:"
	@echo "  make list                   List canonical skills, subagents, rules, and hooks"
	@echo "  make validate               Validate canonical source strictly"
	@echo "  make validate-agy           Validate canonical source + committed tree with agy CLI"
	@echo "  make validate-claude        Validate canonical source + committed tree with claude CLI"
	@echo "  make generate               Regenerate committed target trees (optional TARGET=agy|claude-code)"
	@echo "  make check                  Verify committed target trees have zero drift (optional TARGET=...)"
	@echo "  make install                Generate and install target plugin(s) via native CLI (optional TARGET=...)"
	@echo "  make new-skill NAME=foo     Scaffold a flat skill under skills/foo/"
	@echo "  make new-agent NAME=bar     Scaffold a subagent under agents/bar.md"
	@echo "  make test                   Run unit test suite"

list:
	$(PYTHON) -m skillctl list $(TARGET_FLAG)

validate:
	$(PYTHON) -m skillctl validate --strict

validate-agy: check
	$(PYTHON) -m skillctl validate --strict --agy-cli

validate-claude: check
	$(PYTHON) -m skillctl validate --strict --claude-cli

generate:
	$(PYTHON) -m skillctl generate $(TARGET_FLAG) --strict

check:
	$(PYTHON) -m skillctl generate $(TARGET_FLAG) --check --strict

install:
	$(PYTHON) -m skillctl install $(TARGET_FLAG) --strict

new-skill:
	@test -n "$(NAME)" || (echo "Error: pass NAME=my-skill" && exit 1)
	$(PYTHON) -m skillctl new skill "$(NAME)" --with-references --with-scripts

new-agent:
	@test -n "$(NAME)" || (echo "Error: pass NAME=my-agent" && exit 1)
	$(PYTHON) -m skillctl new agent "$(NAME)"

test:
	$(PYTHON) -m unittest discover -s tests -v
