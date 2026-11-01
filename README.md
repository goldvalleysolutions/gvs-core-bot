# Gold Valley Bots · Bot Core

The stable core image every **[Job] Bot** builds on (`gvs-core-bot`). One image,
first-boot `/setup`, memory, an allowlisted tool set, and the Gold Valley
Solutions theme. Product bots live in their own repos and copy files into `/bot`.

> **Status: core 0.3.0 on `test`.** `/setup`, chat (with history), bot admin, approvals
> in chat, access policy and user logins, the GVS signed-token login (`cli/gvs-root`),
> REST + OpenAPI, MCP at `/mcp` (off by default), and `/health` are in this build.
> `make new-bot SLUG=<slug>` writes a whole bot repo (Dockerfile `FROM core-bot`, `bot/`,
> Makefile, manual-only CI). **Docker Hub:** the first public release is
> `goldvalleysolutions/core-bot:0.3.0` (also `goldvalleysolutions/core-bot:0.3`; never
> `latest`), published by `release.yml` when Mike merges to `main` (merging to `main` is
> the publish switch; manual runs are dry runs). GHCR (`ghcr.io/goldvalleysolutions/core-bot`) publishes from
> `publish.yml` on push to `test` when `GHCR_PUBLISH_ENABLED` is set. Changes:
> [CHANGELOG.md](CHANGELOG.md).

_Screenshot: first-boot `/setup` and chat after the self-test._

## Up and running in 5 minutes

Until publishing is on, build the core yourself (Docker or Colima, arm64 or amd64):

```bash
git clone git@github.com:goldvalleysolutions/gvs-core-bot.git
cd gvs-core-bot
make build          # core-bot:0.3.0 (+ :0.3, :local)
docker run -d -p 8080:8080 -v hello-bot-data:/data \
  -v "$PWD/tests/fixtures/sample-bot:/bot:ro" core-bot:local
```

Open <http://localhost:8080>. **The first thing you see is the setup screen** (`/setup`):
every page redirects there until setup is done. The **bot admin** creates the bot-admin
login, picks the LLM provider and model (the stub model needs no key and costs $0),
enters its key if it has one, and enters any tool credentials this bot needs (Sample:
SMTP host, port, user, password, from). Keys are stored encrypted in the bot's `/data`
volume, write-only and masked. Setup ends with a self-test.

**Email is per bot.** The mail-server setup step, the admin **Email** tab, the
`email.send` tool (chat and MCP) and the `smtp` line in `/health` appear only when the
bot's `bot.yaml` declares email: `email.send` in `tools_allowed` or an `smtp` entry in
`connectors` (Hello, Inbox Assistant and Front Desk declare both). Core alone, or a bot
that does not declare it, has no email step, tab or tool; a call to `email.send` gets a
plain "email is not available for this bot" reply.
`curl -f http://localhost:8080/health` works before and after setup. MCP is off until
the bot admin turns it on in **Admin → Advanced settings → MCP** and adds a token; see
[docs/mcp.md](docs/mcp.md) (including *Connect from Claude*).

**Connectivity rule.** MCP (`/mcp`) is the only general external interface. There is
no general REST API, no `/openapi.json`, `/docs` or `/redoc`. The web UI's own
session-authenticated pages and `/health` are the only other routes. A bot may add a
per-integration inbound webhook (for example Twilio) under `/r/<slug>/` only when that
integration needs one, and it must verify the sender's signature (for example
`X-Twilio-Signature`, or an HMAC with a replay window). Anything else new that is external
goes through MCP, or needs a new, reviewed security model.

A real product bot (Hello, Inbox Assistant, Front Desk, Manuals Expert) is its own
repo: `COPY bot/ /bot/` on top of `FROM ghcr.io/goldvalleysolutions/core-bot:0.3`.

## What it can do

- First-boot `/setup`, bot admin, GVS operator login
- Allowlisted tools; others refused and logged `blocked`
- Memory across `docker restart`
- MCP at `/mcp` after the bot admin turns it on and issues a token
- REST + OpenAPI; product routes mount at `/r/<slug>/`

## Prerequisites

The stub model needs nothing and costs $0. For live mode, enter a key on `/setup`
(Anthropic, OpenAI, OpenRouter, or xAI). Default spend cap is **$25/month**.
CI never holds a provider key. Email tests use a fake SMTP server.

## Estimated monthly cost

The fixture `bot.yaml` profile is **10 chats/day** × **4 turns**. Stub = **$0**.
Live planning range $0.01–0.03/turn; the bot falls back to stub at **$25**.

| How often | How chatty | Est. / month (live) | Notes |
|---|---|---|---|
| Light (2 chats/day) | Short (2 turns) | $0–2 | Under the cap |
| Typical (10 chats/day) | 4 turns | $5–15 | Fixture `cost:` profile |
| Heavy (30 chats/day) | Long (8 turns) | up to **$25** | Then stub |
| Stub only | any | **$0** | CI and first boot |

## Admin

| | Bot admin (client staff) | GVS operator (signed token) |
|---|---|---|
| LLM provider, model, API key | ✅ | ✅ |
| Tool / connector credentials | ✅ | ✅ |
| Theme, spend cap, health, MCP (approvals are decided inline in chat) | ✅ | ✅ |
| Users tab: who can use the bot, user logins (add, reset, remove) | ✅ | ✅ |
| Role, skills, allowed tools | ❌ 404 | ✅ |
| Memory, activity logs, chats, users | ❌ 404 | ✅ |

Bot admin is created on `/setup`. The admin panel **always** needs the admin sign-in.

**Who can use this bot?** (setup step, later Admin → Users): **Anyone** (no login; the
default, and what existing bots migrate to) or **Signed-in users only**. Under
*Signed-in users only*, chat and the bot's user pages (`@user_level` routes such as a
ticket board or manual search) send logged-out browsers to `/login`; users get logins
from Admin → Users. A signed-in user's chats are theirs on any device (`user:<name>`),
like an admin's. Admin-only bot pages stay admin.

**Approvals in chat.** Nothing sits above the admin tabs. The **Chat** tab shows a badge
with the number of pending approvals; the history sidebar marks conversations with a
pending card (a count dot); cards stay in their own conversation. Requests from
visitors, signed-in users or MCP appear in a **Needs approval** group at the top of the
admin's sidebar. Opening one shows that conversation (or the MCP requests) **read-only**:
the admin can Approve or Deny, never chat into someone else's thread. After a decision
the model writes a short follow-up; after a Deny it says the admin declined it.

**Security.** Passwords: at least 12 characters for the admin (setup) and for users (add
and reset), with an inline error otherwise; existing hashes keep working. PBKDF2-SHA256,
600,000 rounds (older hashes are upgraded transparently at the next sign-in). Login
lockout: 5 failures for one account from one IP lock it for 15 minutes (admin and user
logins; logged as `login.failed` / `login.locked`). Visitor/user chat rate limit: setting
`chat_rate_per_min` (default 20 per `gvs_uid` or user, 3x that per IP; 0 = off; admins are
not limited). **Both limits are kept in memory per process:** a restart clears every
lockout and counter, and several workers or replicas each count on their own (run one
process per bot, as the image does). Details: [docs/security.md](docs/security.md). Every response sends CSP (`'self'`, no inline script), `X-Frame-Options:
DENY` / `frame-ancestors 'none'`, `Referrer-Policy: strict-origin-when-cross-origin` and
`X-Content-Type-Options: nosniff`. Over HTTPS cookies get `Secure` and responses get HSTS.
HTTPS is the request scheme (uvicorn `--proxy-headers`) or `X-Forwarded-Proto: https`
from a peer in `GVS_TRUSTED_PROXIES` (comma-separated IPs, default `127.0.0.1,::1`).
The session cookie `gvs_sid` lasts 24 h (`Max-Age=86400`). The GVS operator login is `cli/gvs-root login`
(short-lived Ed25519 token, `keys/gvs_root.pub`). No password, no self-hoster
root. A **Powered by Gold Valley Solutions** footer always shows.

## Configuration

| Item | Where | Notes |
|---|---|---|
| Bot manifest | `bot/bot.yaml` in the bot repo; fixture `tests/fixtures/sample-bot/bot.yaml` | Validated by `make lint-bot BOT=<path>` against `schema/bot.schema.json` |
| Images | `ghcr.io/goldvalleysolutions/core-bot`, `<slug>-bot` | Bot images build `FROM` a pinned core `X.Y` (`ARG CORE`, `core:` in `bot.yaml`); see [docs/extending.md](docs/extending.md) |
| Data | `/data/bot.db` + `/data/bot.key` | **One** SQLite DB for settings, encrypted secrets, role/skill edits, memory, chat history and logs. Master key is 0600. Image role and skill files are seeded into it on first boot. Delete the volume to start over |
| Port | `8080` | Runs as a non-root user |
| External interface | `/mcp` only | No general REST API or OpenAPI docs; per-integration webhooks under `/r/<slug>/` must verify signatures |
| MCP | `/mcp` | Off by default; bot-admin token; [docs/mcp.md](docs/mcp.md) |
| Chat history | `/` sidebar | Per visitor (`gvs_uid` cookie), per signed-in user or per admin user; only the owner can open or delete a chat (admins may open others' chats read-only from **Needs approval**) |
| Access | Admin → Users | `access_policy`: `anyone` (default) or `signed_in`; `chat_rate_per_min` (default 20); `GVS_TRUSTED_PROXIES` env |
| Scheduled jobs | `jobs` in `/bot/services/*.py` | `core.sdk.jobs.Job`: `daily HH:MM` or cron, in the bot's `timezone` setting; schedule editable via setting `jobs.<name>.schedule`; `run_now()` on demand; no overlap, errors logged, clean shutdown. See [docs/extending.md](docs/extending.md#scheduled-jobs) |
| Retention | Admin → Advanced → Data | Visitor chats deleted after 90 days idle, admin chats kept, log kept 365 days (0 = forever). Cleanup runs daily in-process and is logged. Shows `bot.db` size and row counts |
| LLM provider default | `/setup` model step | Preselects the first provider with a key (env `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `OPENROUTER_API_KEY`, `XAI_API_KEY`, or a saved key), in that order; none → Anthropic. Only presence is checked; key values are never rendered. A blank model uses the provider's recommended default (Anthropic: `claude-sonnet-5-5`) |
| PDF text | `core.pdf` | `extract_pdf_text` / `extract_pdf_text_async`: child process (minimal env, no secrets), 5 s timeout, RLIMIT_CPU and RLIMIT_AS (512 MB), at most min(CPUs, 4) at once (`PdfExtractBusy` past that), 32 MB inflate cap, 2 MiB text cap; refuses with a user-safe `PdfExtractError` naming the file. See [docs/extending.md](docs/extending.md#pdf-text-corepdf) |
| LLM reply length | `GVS_LLM_MAX_TOKENS` env | `max_tokens` sent to every LLM adapter. Default 1024; integer 1–8192, anything else falls back to 1024 with a warning. A reply stopped by the limit logs a warning (no content) |
| Spend cap | bot admin | Default $25/month; override in admin; fallback to stub at the cap |
| Version | `VERSION` | Drives image tags `X.Y.Z`, `X.Y`, `sha-<7>`. Never `latest` |

## Updates and backups

`make build` (or pull a published tag). Back up `bot.db` and `bot.key`
separately. Delete the volume to start over.

## FAQ

**Working with health records?** When you run a project yourself, you choose an
AI provider and host that fit your compliance needs. Our hosting and builds
don't process patient health information.

**Can it browse the web?** No. That is not on `tools_allowed` and a call is
refused and logged.

**Does CI send real email?** No. Tests and the image job use a local fake SMTP
server.

## Help and paid services

Gold Valley Solutions offers paid **setup, configuration, training and hosting**.
See the [Gold Valley Bots pricing page](https://www.goldvalleysolutions.com/).

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
© 2026 Gold Valley Solutions LLC.

## Development

```bash
git clone git@github.com:goldvalleysolutions/gvs-core-bot.git && cd gvs-core-bot
python3.12 -m venv .venv && . .venv/bin/activate
make install        # pinned, hash-checked dev dependencies
make check          # ruff + pytest + pip-audit + lint-bot
make smoke          # docker build core-bot, /health = 200 within 60 s
make mcp-e2e        # official MCP client against core-bot:local + sample-bot
make new-bot SLUG=demo   # write a whole bot repo (or: python scripts/new_bot.py demo)
make scaffold-smoke # throwaway repo: lint, tests, /setup green
```

### Browser (e2e) tests

`tests/e2e/` is a Playwright suite (Python `playwright` pinned in `requirements-dev.txt`).
Each test starts a real uvicorn server on a temp `/data` with the stub model, and runs in
two projects: `[desktop]` (1280x800) and `[mobile]` (iPhone 13 profile). Provider HTTP
(OpenRouter, OpenAI, Anthropic, xAI) is faked in-process, so no keys and no cost.

```bash
make browsers       # once: python -m playwright install chromium
make e2e            # e2e only; fails (not skips) if Chromium is missing
make test           # unit + e2e (e2e runs last; skips clearly if no browser)
make e2e-live       # opt-in: ONE cheap OpenRouter chat; needs OPENROUTER_API_KEY
```

`pytest -q` (and so gvs-factory `verify-local.sh`) runs the suite; it must pass. On a
failure, a screenshot and a trace are saved to `tests/e2e/artifacts/` (gitignored); open
a trace with `python -m playwright show-trace <file>.zip`. The live test is marked
`@pytest.mark.live`, deselected by default and skipped unless `GVS_E2E_LIVE=1`.
New tests: use the `server` / `ready` / `page` fixtures and `tests/e2e/helpers.py`.

Building a new bot: `make new-bot SLUG=<slug>`, then
[docs/extending.md](docs/extending.md). MCP: [docs/mcp.md](docs/mcp.md).
Rules: [AGENTS.md](AGENTS.md). PRs go to `test`; only Mike merges `main`.
Run `make lint && make test && make audit` locally.
Checks run locally before merge: gvs-factory `scripts/verify-local.sh` on the PR head commit (CI minutes standard v2). Paste its Local verification block into the PR description; PR-triggered CI is removed.
