# gvs-box-base (Role in a Box core) developer commands. Run `make help` for the list.
PYTHON ?= python3
BOX ?=
PLATFORM ?=
VERSION := $(shell cat VERSION)
MINOR := $(basename $(VERSION))
PLATFORM_FLAG := $(if $(PLATFORM),--platform $(PLATFORM),)

.DEFAULT_GOAL := help
.PHONY: help install lock test lint format lint-box audit secrets build smoke check hello-steps mcp-e2e

help: ## Show this list
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-10s %s\n", $$1, $$2}'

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

lint-box: ## Validate boxes/$(BOX)/box.yaml against schema/box.schema.json (BOX=<slug>)
	@if [ -z "$(BOX)" ]; then echo "usage: make lint-box BOX=<slug>  (e.g. BOX=hello)" >&2; exit 2; fi
	@if [ ! -d "boxes/$(BOX)" ]; then echo "FAIL no such box: boxes/$(BOX)" >&2; exit 1; fi
	$(PYTHON) -m core.config.lint boxes/$(BOX)

audit: ## pip-audit the locked dependencies; any finding fails
	$(PYTHON) -m pip_audit --strict --require-hashes --disable-pip -r requirements-dev.txt

secrets: ## gitleaks scan of the git history and working tree
	gitleaks git --redact --no-banner .
	gitleaks dir --redact --no-banner .

build: ## Build gvs-box-base (:X.Y.Z, :X.Y, :local), then hello-in-a-box FROM it (PLATFORM=linux/arm64 optional)
	docker build $(PLATFORM_FLAG) -t gvs-box-base:$(VERSION) -t gvs-box-base:$(MINOR) -t gvs-box-base:local \
	  --build-arg CORE_VERSION=$(VERSION) --build-arg IMAGE_TAG=gvs-box-base:$(VERSION)-local .
	docker build $(PLATFORM_FLAG) -t hello-in-a-box:$(VERSION) -t hello-in-a-box:local -t hello-in-a-box \
	  --build-arg IMAGE_TAG=hello-in-a-box:$(VERSION)-local -f boxes/hello/Dockerfile .

smoke: build ## Build, import cryptography _rust in both images, /health = 200 within 60 s
	scripts/smoke.sh gvs-box-base:local 18080 60
	scripts/smoke.sh hello-in-a-box:local 18081 60

hello-steps: ## AC-13 steps 1–9 against hello-in-a-box:local (stub + fake SMTP + MCP)
	scripts/hello-steps.sh hello-in-a-box:local 18082

mcp-e2e: ## Official MCP client against a running image (used by CI mcp-e2e)
	$(PYTHON) scripts/mcp_e2e.py --image gvs-box-base:local --box tests/fixtures/mcp-box

check: lint test audit ## lint + test + audit (no Docker needed)
	$(MAKE) lint-box BOX=hello
