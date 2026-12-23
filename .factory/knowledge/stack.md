# Stack

Derived from `pyproject.toml`, `Makefile`, and `Dockerfile` on `test` branch.

| Layer | Choice | Version |
| --- | --- | --- |
| Language | Python | 3.12 |
| Framework | FastAPI | 0.165.0 |
| Server | Uvicorn | 0.54.0 |
| Config | PyYAML | 6.0.4 |
| Schema | jsonschema | 4.26.0 |
| Crypto | cryptography | 50.0.2 |
| MCP | mcp | 2.3.0 |
| Linter | Ruff | 0.17.6 |
| Test | pytest | 9.2.0 |
| HTTP client | httpx2 | 2.16.2 |
| Dep audit | pip-audit | 2.10.1 |
| Browser e2e | Playwright | 1.65.2 |
| Container | Docker | multi-arch (amd64, arm64) |
| Registry | Docker Hub | goldvalleysolutions/core-bot |

## Rules

- **ST-001 (must)**: Python 3.12 only (`requires-python = ">=3.12,<3.13"`). No other Python version.
- **ST-002 (must)**: Pin every direct dependency to an exact version in `pyproject.toml`. Lock all transitive deps with hashes in `requirements*.txt` via `make lock` (uses `uv pip compile`).
- **ST-003 (must)**: No vendor SDKs for LLM providers unless explicitly agreed in a PR. Use the internal adapter interface (`core.llm.base.LLMAdapter`).
- **ST-004 (must)**: Container builds target `linux/amd64` and `linux/arm64`. Use `docker/build-push-action` with GHA cache.
- **ST-005 (must)**: Image tags are `X.Y.Z` and `X.Y`. Never tag or build `:latest`.
