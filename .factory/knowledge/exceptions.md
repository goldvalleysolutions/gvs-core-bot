# Exceptions

Rules that differ from shared standards, with justification. Each references the shared rule it overrides.

## CI minutes (overrides ci-minutes.md)

**Exception-001**: This repo uses `pip-audit` instead of `npm audit` (Python project, not Node).
- Shared rule: `npm audit --audit-level=high`
- Local override: `make audit` runs `pip-audit --strict --require-hashes`
- Configured in: `config.yaml` `commands.audit`

**Exception-002**: E2e command is `make e2e` (runs pytest with Playwright), not `npx playwright test`.
- Shared rule: Default `npx playwright test`
- Local override: `make e2e` which runs `GVS_E2E_REQUIRED=1 python -m pytest tests/e2e -q`
- Configured in: `config.yaml` `commands.e2e`

**Exception-003**: No `typecheck` command. Python type hints are checked by Ruff linter rules, not a separate type checker like mypy.
- Shared rule: `npm run typecheck`
- Local override: Ruff lint includes type-related rules (UP, B). No separate mypy.
- Assumption, pending Mike's confirmation: Ruff's type rules are sufficient for this codebase.

## Bot architecture (overrides bot-architecture.md)

No exceptions. This repo **is** the Core that BOT-003 references; it's not `FROM` anything.

## Definition of done (overrides definition-of-done.md)

No exceptions. All GV-* and E2E-* rules apply as written.
