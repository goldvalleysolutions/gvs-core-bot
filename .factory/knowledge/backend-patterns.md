# Backend patterns

Derived from `core/` codebase analysis on `test` branch. Source: AGENTS.md "Code rules" section and actual code patterns.

## Module structure

- **BE-001 (must)**: Core code lives in `core/{sdk,plugins,jobs,config,setup,loop,llm,tools,memory,admin,auth,ui,store,services,api,mcp,pdf}/` plus `core/app.py`. One job per module; split a file before it passes ~300 lines. Keep core Python (excluding tests) at or under ~3,000 lines (`cloc core/`).
  Example: `core/llm/base.py`, `core/store/db.py`

- **BE-002 (must)**: One config loader. Settings, `VERSION` and `bot.yaml` are read only through `core/config/`. No other module reads env vars or config files directly.
  Example: `core/config/loader.py`

- **BE-003 (must)**: No bot-repo code in core. `core/` never imports from a bot checkout and never hard-codes a bot name. Bot behavior comes from `/bot` through the extension points.
  Example: `core/plugins/` loads bot files at runtime without importing them

## LLM adapters

- **BE-004 (must)**: One LLM interface. Every adapter implements `core.llm.base.LLMAdapter`, one module each (`stub` default, `openai_compat` by `base_url`, `anthropic`).
  Example: `core/llm/stub.py`, `core/llm/anthropic.py`, `core/llm/openai_compat.py`

- **BE-005 (must)**: Stub is the default. The stub adapter (`core.llm.stub`) is the default for unconfigured bots and all tests/CI. No network calls, no paid provider calls in tests.
  Example: `DEFAULT_ADAPTER = "stub"` in `core/llm/base.py`

## Storage

- **BE-006 (must)**: One SQLite DB (`/data/bot.db`) holds everything the core saves. Do not add a second store.
  Example: `core/store/db.py`

- **BE-007 (must)**: Secrets encrypted at rest using the master key (`/data/bot.key`). Never log or expose decrypted secrets.
  Example: `core/store/crypto.py`

## Extension points

- **BE-008 (must)**: Bot extensions register through the SDK contracts in `core/sdk/`. Points: Tools (`@tool`), Services (`@public`, `@user_level`), Jobs (`Job`), Connectors, Wizard steps, Admin panels.
  Example: `core/sdk/tool.py`, `core/sdk/service.py`

- **BE-009 (must)**: Bot add-on routes under `/r/<slug>/` require the bot-admin session by default. Use `@user_level` to follow the access policy, `@public` only for signature-verified webhooks.
  Example: `core/app.py:_addon_guard()`

## Error handling

- **BE-010 (should)**: Raise `ManifestError` for invalid bot configuration. The app returns 503 with the error message until fixed.
  Example: `core/config/loader.py`

- **BE-011 (should)**: Background jobs log errors but never crash the app. `core/jobs/runner.py` catches exceptions and continues.
  Example: `core/jobs/runner.py`
