# Security

Derived from `core/security.py`, `core/auth/`, `core/store/crypto.py`, and AGENTS.md security sections on `test` branch.

## Authentication

- **SEC-001 (must)**: First-boot setup (`/setup`) requires the bot-admin to create their login. Keys are write-only and masked in the UI. Never add a route that bypasses this.
  Example: `core/setup/`

- **SEC-002 (must)**: GVS operator login authenticates with a GVS-signed short-lived Ed25519 token (at most 15 minutes, bot-bound, one-time nonce) verified against `keys/gvs_root.pub`. No password, no self-hoster key option.
  Example: `core/auth/token.py`, `cli/gvs-root`

- **SEC-003 (must)**: Session cookies are HttpOnly, SameSite=Lax, and Secure when served over HTTPS.
  Example: `core/auth/users.py`, `core/security.py`

- **SEC-004 (must)**: CSRF protection on all state-changing requests. Use `csrf.field(request)` in forms and `csrf.valid(request, form)` on POST handlers.
  Example: `core/auth/csrf.py`

## Secrets management

- **SEC-005 (must)**: Secrets encrypted at rest in SQLite using the master key. Never commit keys, tokens, passwords, or `.env` files.
  Example: `core/store/crypto.py`

- **SEC-006 (must)**: Provider keys exist only in a running bot's `/data`, entered by the user on `/setup`. No keys in CI, env files, or the repo.
  Example: AGENTS.md "CI is stub-only"

## Network security

- **SEC-007 (must)**: Security headers on every response: CSP (self only, no inline script), X-Frame-Options DENY, Referrer-Policy strict-origin-when-cross-origin, X-Content-Type-Options nosniff.
  Example: `core/security.py:SecurityHeadersMiddleware`

- **SEC-008 (must)**: HSTS (`max-age=31536000; includeSubDomains`) on all HTTPS responses.
  Example: `core/security.py`

- **SEC-009 (must)**: No general REST API. MCP (`/mcp`) is the only general external interface. No `/openapi.json`, `/docs`, or `/redoc`. Tests enforce this (`tests/test_services.py::test_no_public_rest_api`).
  Example: `core/app.py:create_app()` with `openapi_url=None, docs_url=None, redoc_url=None`

## Access control

- **SEC-010 (must)**: Bot add-on routes under `/r/<slug>/` require the bot-admin session by default. `@public` is only for signature-verified webhooks (e.g., `X-Twilio-Signature`).
  Example: `core/app.py:_addon_guard()`

- **SEC-011 (must)**: Tools in a bot's `approval_required` list never run straight from chat: they queue an inline approval card that only the bot admin / GVS operator decides.
  Example: `core/services/actions.py`

- **SEC-012 (must)**: Rate limiting on login attempts (`LoginLimiter`) and chat messages (`RateLimiter`).
  Example: `core/auth/limits.py`

## Mail security

- **SEC-013 (must)**: The IMAP connector (`core/tools/imap.py`) is read-only: never add flag, move, delete, or expunge calls. The only mailbox write is `email.send`'s APPEND to Sent.
  Example: `core/tools/imap.py`

- **SEC-014 (must)**: Tools returning outside content use `untrusted=True` (`core/tools/untrusted.py`).
  Example: `core/tools/untrusted.py`

## Dependency security

- **SEC-015 (must)**: `make lint`, `make test`, `make audit` (pip-audit), and gitleaks must all be clean. Fix or upgrade; never add ignores to get green without a written reason in the PR.
  Example: AGENTS.md "Audits at 0"
