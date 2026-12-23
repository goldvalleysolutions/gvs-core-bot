# Testing

Derived from `tests/` structure and `conftest.py` patterns on `test` branch. Source: AGENTS.md "Code rules" section and pyproject.toml.

## Core test rules

- **TS-001 (must)**: Every module in `core/` has a test in `tests/`. New behavior ships with its test in the same PR.
  Example: `core/store/db.py` → `tests/test_store.py`

- **TS-002 (must)**: Tests and CI use the stub model and stub connectors, with HTTP mocked. No provider keys in CI, env files, GitHub secrets or the repo; no paid calls.
  Example: `conftest.py:_fast_password_hashing`, `conftest.py:_fake_mail_network`

- **TS-003 (must)**: Tests check behavior through the FastAPI test client (`TestClient`), not implementation details.
  Example: `conftest.py:app_client()`, `conftest.py:chat()`

## Playwright e2e

- **TS-004 (must)**: UI changes need a Playwright test in `tests/e2e/` that runs in both the `[desktop]` and `[mobile]` projects.
  Example: `tests/e2e/`

- **TS-005 (must)**: E2e uses the stub model and in-process provider fake (`tests/e2e/fake_providers.py`); never a real key.
  Example: See `GVS_E2E_REQUIRED=1` in Makefile

- **TS-006 (must)**: Only `@pytest.mark.live` tests may call a real provider, opt-in via `GVS_E2E_LIVE=1`, one cheap request, and they never log a key.
  Example: `make e2e-live`

- **TS-007 (must)**: Every e2e failure saves a screenshot and trace to `tests/e2e/artifacts/`.
  Example: pytest config in `pyproject.toml`

## Fixtures

- **TS-008 (should)**: Use `tests/fixtures/sample-bot/` as the canonical test bot. Core CI uses this tiny fixture so it never needs a real product bot.
  Example: `conftest.py:SAMPLE_BOT`

- **TS-009 (should)**: For tests needing password hashing, the fixture uses 1,000 PBKDF2 rounds (not production 600k) for speed; production rounds are tested separately in `tests/test_access_hardening.py`.
  Example: `conftest.py:_fast_password_hashing`

## Mail testing

- **TS-010 (must)**: Tests use `tests/fakeimap.py` and `tests/fakesmtp.py`, never a real mailbox. Mail network tests use a test CA (`tests/tlsfake.py`).
  Example: `conftest.py:_fake_mail_network`
