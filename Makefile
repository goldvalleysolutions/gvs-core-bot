# gvs-bot-core (Gold Valley Bots core) developer commands. Run `make help` for the list.
PYTHON ?= python3
BOT ?=
DEST ?=
PLATFORM ?=
VERSION := $(shell cat VERSION)
MINOR := $(basename $(VERSION))
PLATFORM_FLAG := $(if $(PLATFORM),--platform $(PLATFORM),)

.DEFAULT_GOAL := help
.PHONY: help install lock test lint format lint-bot audit secrets build smoke check mcp-e2e new-bot scaffold-smoke

help: ## Show this list
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-16s %s\n", $$1, $$2}'

install: ## Install pinned dev dependencies (hash-checked)
	$(PYTHON) -m pip install --require-hashes -r requirements-dev.txt

lock: ## Regenerate requirements*.txt from pyproject.toml (needs uv)
	uv pip compile pyproject.toml --python-version 3.12 --universal --generate-hashes --custom-compile-command "make lock" -o requirements.txt
	uv pip compile pyproject.toml --extra dev --python-version 3.12 --universal --generate-hashes --custom-compile-command "make lock" -o requirements-dev.txt

test: ## Run pytest
	$(PYTHON) -m pytest

lint: ## Ruff lint + format check
	$(PYTHON) -m ruff check .
	$(PYTHON) -m ruff format --check .

format: ## Apply ruff formatting and safe fixes
	$(PYTHON) -m ruff check --fix .
	$(PYTHON) -m ruff format .

lint-bot: ## Validate $(BOT)/bot.yaml against schema/bot.schema.json (BOT=<path>)
	@if [ -z "$(BOT)" ]; then echo "usage: make lint-bot BOT=<path>  (e.g. BOT=tests/fixtures/sample-bot)" >&2; exit 2; fi
	@if [ ! -d "$(BOT)" ]; then echo "FAIL no such bot: $(BOT)" >&2; exit 1; fi
	$(PYTHON) -m core.config.lint "$(BOT)"

new-bot: ## Create a whole bot repo at DEST (default ./gvs-$(SLUG)-bot)
	@if [ -z "$(SLUG)" ]; then echo "usage: make new-bot SLUG=<slug>  (e.g. SLUG=demo DEST=../gvs-demo-bot)" >&2; exit 2; fi
	$(PYTHON) scripts/new_bot.py "$(SLUG)" $(if $(DEST),--dest "$(DEST)",) $(if $(FORCE),--force,)

audit: ## pip-audit the locked dependencies; any finding fails
	$(PYTHON) -m pip_audit --strict --require-hashes --disable-pip -r requirements-dev.txt

secrets: ## gitleaks scan of the git history and working tree
	gitleaks git --redact --no-banner .
	gitleaks dir --redact --no-banner .

build: ## Build bot-core:$(VERSION), :$(MINOR), :local (PLATFORM=linux/arm64 optional)
	docker build $(PLATFORM_FLAG) -t bot-core:$(VERSION) -t bot-core:$(MINOR) -t bot-core:local \
	  --build-arg CORE_VERSION=$(VERSION) --build-arg IMAGE_TAG=bot-core:$(VERSION)-local .

smoke: build ## Build, import cryptography _rust, /health = 200 within 60 s
	scripts/smoke.sh bot-core:local 18080 60

mcp-e2e: ## Official MCP client against a running image (used by CI mcp-e2e)
	$(PYTHON) scripts/mcp_e2e.py --image bot-core:local --bot tests/fixtures/sample-bot

scaffold-smoke: ## Generate a throwaway bot repo, lint, and prove /setup (KEEP=1 to leave DEST)
	$(PYTHON) scripts/new_bot.py scaffold-smoke --dest "$(or $(DEST),./gvs-scaffold-smoke-bot)" --force
	$(MAKE) lint-bot BOT=$(or $(DEST),./gvs-scaffold-smoke-bot)/bot
	$(PYTHON) -m pytest tests/test_new_bot.py
	@if [ "$(KEEP)" != "1" ]; then rm -rf "$(or $(DEST),./gvs-scaffold-smoke-bot)"; fi

check: lint test audit ## lint + test + audit (no Docker needed)
	$(MAKE) lint-bot BOT=tests/fixtures/sample-bot
