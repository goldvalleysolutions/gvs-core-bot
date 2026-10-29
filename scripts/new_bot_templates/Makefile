# {{NAME}} developer commands.
PYTHON ?= python3
SLUG ?= {{SLUG}}
CORE ?= {{CORE}}
CORE_IMAGE ?= ghcr.io/goldvalleysolutions/bot-core:$(CORE)
PLATFORM ?=
PLATFORM_FLAG := $(if $(PLATFORM),--platform $(PLATFORM),)

.DEFAULT_GOAL := help
.PHONY: help build lint-bot steps

help: ## Show this list
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-16s %s\n", $$1, $$2}'

build: ## Build {{IMAGE}}:local FROM $(CORE_IMAGE)
	docker build $(PLATFORM_FLAG) --build-arg CORE=$(CORE) --build-arg CORE_IMAGE=$(CORE_IMAGE) \
	  --build-arg IMAGE_TAG={{IMAGE}}:local -t {{IMAGE}}:local -t {{IMAGE}} .

lint-bot: ## Validate bot/bot.yaml via the pinned core image
	docker run --rm -v "$(CURDIR)/bot:/bot:ro" $(CORE_IMAGE) python -m core.config.lint /bot

steps: ## Walkthrough against {{IMAGE}}:local (add scripts/{{SLUG}}-steps.sh)
	@if [ -f scripts/{{SLUG}}-steps.sh ]; then scripts/{{SLUG}}-steps.sh {{IMAGE}}:local; \
	else echo "Add scripts/{{SLUG}}-steps.sh when this bot has a walkthrough." >&2; exit 1; fi
