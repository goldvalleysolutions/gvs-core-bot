# Changelog

Core image: `goldvalleysolutions/core-bot` (Docker Hub, public).
Tags are `X.Y.Z` and `X.Y`; never `latest`. Bots pin `core: "X.Y"` in `bot.yaml`.

## Unreleased

### Changed
- **Registry:** Docker Hub (`goldvalleysolutions/core-bot`) is the only core registry.
  Removed the GHCR `publish.yml` workflow. `new-bot` templates now build `FROM`
  `goldvalleysolutions/core-bot:<X.Y>` and their manual CI no longer logs in to a
  registry, so building a bot needs no `docker login` or `read:packages` token.

### Added
- **Mail:** read-only IMAP connector (stub/live, UID sync, caps), Mail account setup step
  (Gmail/Zoho/M365 presets, IMAP + SMTP connection test), `email.send` copies to Sent.
- **Untrusted content:** `@tool(untrusted=True)` output is tagged; later actions in the
  same turn need owner approval.
- **Admin schedules:** time zone and per-job schedule fields, saved through the jobs
  runner (`set_schedule`, `jobs.<name>.schedule`; cron weekday 7 = Sunday). A bad time
  zone or schedule saves nothing and shows "Not saved: …" with the typed values.

### Security
- **Mail TLS:** IMAP and SMTP never send a password without TLS (implicit TLS on 993/465,
  required STARTTLS elsewhere, verified certificates).
- **Mail SSRF guard:** mail ports only; internal and metadata addresses refused unless
  `MAIL_ALLOW_PRIVATE_HOSTS=1` (LAN mail).
- **Read-only IMAP:** FETCH item allow-list (PEEK only), sealed raw client, quoted mailbox
  names. Untrusted tags carry a random nonce and lookalike closing tags are defanged.

## 0.3.0 — 2026-10-30

First Docker Hub release: `goldvalleysolutions/core-bot:0.3.0` (and `:0.3`). Published
by `release.yml` when this version is merged to `main` (no repo variables; manual runs
are dry runs).

### Added
- **Chat history and retention:** a conversation sidebar (new chat, rename, delete), the
  same history on any device for admins and signed-in users, and configurable retention.
- **Approvals in chat and over MCP:** tools that need approval show an inline card in the
  conversation, and the model follows up after Approve or Deny. A Deny follow-up says
  clearly that the admin declined it.
  - The Chat tab has a pending-approvals badge, and the sidebar marks conversations with
    pending cards.
  - A read-only **Needs approval** group lists visitor, user and MCP requests.
  - MCP has `approvals.*` tools, and every decision is logged.
- **Access policy and users:** a setup step "Who can use this bot?" (Anyone / Signed-in
  users only), and an Admin → **Users** tab to add, reset and remove users and switch the
  policy.
  - User login and logout pages, with per-user chat history.
  - The admin panel always needs the admin login.
  - Admin and user logins lock for 15 minutes after 5 failures per account+IP.
- **Passwords:** new passwords need at least 12 characters (admin at setup, user add and
  reset), with inline errors. Hashing is PBKDF2-SHA256 at 600,000 rounds, and older hashes
  are rehashed transparently at the next sign-in.
- **Chat rate limit:** `chat_rate_per_min` (default 20 per visitor or user, 3x per IP;
  0 = off; admins exempt). Blocked messages get HTTP 429 and a friendly message.
- **Security headers:** CSP (`'self'`, no inline script), `X-Frame-Options: DENY` /
  `frame-ancestors 'none'`, `Referrer-Policy: strict-origin-when-cross-origin` and
  `nosniff`.
  - On HTTPS, cookies get `Secure` and responses send HSTS. HTTPS is the request scheme,
    or `X-Forwarded-Proto` from `GVS_TRUSTED_PROXIES`.
  - `gvs_sid` has `Max-Age=86400`.
  - See [docs/security.md](docs/security.md).
- **MCP token scope:** each token has its own scope, adjustable in Admin → MCP.
- **SDK:** the `@user_level` route decorator (follows the access policy), alongside admin
  (the default) and `@public` (always open, for signed webhooks).
- **Tests:** a Playwright end-to-end suite (desktop and mobile) covering setup, chat,
  approvals, access and the admin panel.

### Breaking
- **Bot routes are admin-only by default.** Pages that visitors or users must reach need
  `@user_level` (or `@public` for signed webhooks).
- **12+ character passwords for new accounts**, including the admin password at `/setup`
  (shorter ones get HTTP 400). Existing hashes keep working.
- **Setup has a new step** ("Who can use this bot?"). Clients that skip it get Anyone.
- **CSP blocks inline scripts, inline event handlers and inline styles** in bot pages.
  Move them to static files.
- **The visitor chat rate limit and login lockout** can affect scripted tests. Set
  `chat_rate_per_min` to 0 in tests, or run those steps as admin.
- **Bots must pin `core: "0.3"`** to run on this image.

## 0.2.0

Baseline: `/setup`, chat, bot admin, the GVS signed-token login, REST + OpenAPI, MCP at
`/mcp`, and `/health`.
