# Extending the core: how a [Job] Bot is built

The core is a **stable base image**, `ghcr.io/goldvalleysolutions/core-bot:<X.Y.Z>`
(also tagged `X.Y` and `sha-<7>`; never `latest`). A bot image builds `FROM` a
pinned core `X.Y` and adds files under `/bot`. It never patches core code;
needing more is a core change with a new core version, never a fork.

## Day one: `new-bot <slug>`

From this checkout, create a whole bot repo (minimal valid bot, not a Hello clone).
No hand edits should be required before `make lint-bot`, pytest against `bot/`,
and `docker run` → `/setup`.

```bash
make new-bot SLUG=demo          # or: python scripts/new_bot.py demo
# writes ./gvs-demo-bot/ (Dockerfile, bot/, Makefile, manual-only CI)
make lint-bot BOT=gvs-demo-bot/bot
make test
cd gvs-demo-bot && make build CORE_IMAGE=core-bot:0.3
docker run -d -p 8080:8080 -v demo-bot-data:/data demo-bot
# open http://localhost:8080 → /setup, stub model, self-test green
```

`make scaffold-smoke` generates a throwaway `gvs-scaffold-smoke-bot` repo and
proves that path. Product bots live in their own GitHub repos
(`gvs-hello-bot`, `gvs-inbox-assistant-bot`, `gvs-front-desk-bot`,
`gvs-manuals-expert-bot`).

```dockerfile
ARG CORE=0.3                    # pin X.Y (picks up patches); never latest
ARG CORE_IMAGE=ghcr.io/goldvalleysolutions/core-bot:${CORE}
FROM ${CORE_IMAGE}
COPY bot/ /bot/
```

Local `make build` in this core repo tags `core-bot:<X.Y>` so a bot checkout can
`make build CORE_IMAGE=core-bot:0.3` without a registry. Do not use
`FROM ${CORE_IMAGE}:${CORE} AS base` / `FROM base`.

`bot.yaml` pins the same version: `core: "0.3"`. The core refuses to start (and
`/health` returns 503) if it doesn't satisfy the pin: 0.x needs the same minor, from
1.0 on, the same major and a minor at or above the pin.

Names: core repo `gvs-core-bot`; core image `core-bot`; bot image `<ns>/<slug>-bot`
(product "[Job] Bot"); bot files at repo-root `bot/`. Example: slug `hello` →
`gvs-hello-bot` → `<ns>/hello-bot` ("Hello Bot").

## Extension points (`core/sdk/`)

| A bot adds | Where | Contract | Status |
|---|---|---|---|
| Role, skills, theme, demo | `/bot/role.md`, `skills/*/SKILL.md`, `theme.yaml`, `demo/` | `bot.yaml` validated against `schema/bot.schema.json` | schema + `make lint-bot` |
| Tools | `/bot/tools/*.py` (0-3) or a package in the `gvs_core_bot.tools` entry-point group | `@tool("name")` from `core.sdk`; offered only if listed in `tools_allowed`, others refused + logged `blocked` | decorator + registry |
| Approvals | `approval_required: [tool, …]` in `bot.yaml` | listed tools are queued as an inline approval card in chat instead of running; only the bot admin / GVS operator decides (see docs/mcp.md#approvals) | manifest key |
| Services (routes, jobs) | `/bot/services/*.py`, `services: services/` | module exposes `router` (FastAPI, mounted under `/r/<slug>/`, **bot-admin session by default; `@user_level` follows the access policy; `@public` is always open**) and/or `jobs` (list of `core.sdk.jobs.Job`, see [Scheduled jobs](#scheduled-jobs)) | routes + jobs runner |
| Connectors | `/bot/connectors/*.py`, listed under `connectors` | subclass `core.sdk.connector.Connector` (stub + live); secret **names** in `bot.yaml` | contract only |
| Setup steps | `/bot/wizard/*.yaml`, listed under `wizard` | extra steps appended to the core first-boot `/setup` flow | contract only |
| Admin panels | `/bot/admin/*.yaml`, listed under `admin_panels` | fields + `level: bot_admin` or `root` | contract only |
| MCP tools | `@tool(..., expose=["mcp"])` + optional `mcp.expose` in `bot.yaml` | Core offers `ask`, `search`, `list_items` (and `get_request` in write modes). A bot tool is listed only if it is allowed, exposed, and named in `mcp.expose`. See [mcp.md](mcp.md). | core adapter |

The plugin loader (`core/plugins/`) reads `/bot/bot.yaml` at startup and registers
everything above. Contracts in `core/sdk/` change only with a minor (new point) or major
(breaking) core version bump.

## Scheduled jobs
A service module may expose `jobs = [Job("daily_brief", fn, schedule="daily 07:00")]`
(`from core.sdk.jobs import Job`). The core runner (`core/jobs/`) starts with the app and
stops cleanly with it (running jobs get 10 s, then are cancelled).

| Item | Behavior |
|---|---|
| Schedule | `daily HH:MM` or 5-field cron (`min hour day month weekday`, `*`, `a,b`, `a-b`, `*/n`; weekday 0 = Sunday). `off` or none = on demand only. A plain callable in `jobs` is on demand only |
| Timezone | Setting `timezone` (IANA name, e.g. `America/New_York`); default the container's local time |
| Edit at run time | Setting `jobs.<name>.schedule` overrides the `bot.yaml`/code default; picked up within ~20 s. Bad values are logged and ignored |
| On demand | `core.sdk.jobs.run_now("daily_brief")` (e.g. from a tool for "brief me"); returns `False` if unknown or already running |
| Function | `fn(ctx)` or `fn()`, sync (runs in a thread) or async; `ctx` is `JobContext(store, name, trigger)` |
| Safety | The same job never overlaps itself; an exception is logged (`gvs.jobs`) and recorded in `jobs.<name>.last_status`, the app keeps running |

## Mail (IMAP read-only + SMTP)

Declare `connectors: imap: {mode: live|stub, secrets: [IMAP_HOST, IMAP_PORT, IMAP_SENT]}`
next to `smtp` and setup shows one **Mail account** block: provider presets (Gmail, Zoho,
Outlook/M365, other), IMAP + SMTP fields, one app password, and **Test connection**
(IMAP login + EXAMINE, SMTP EHLO/STARTTLS/AUTH; nothing sent, nothing saved).
`core.tools.imap.ImapConnector` reads only (EXAMINE, `UID SEARCH`, `BODY.PEEK` fetch;
STORE/COPY/MOVE/EXPUNGE/APPEND/SELECT are refused), syncs by UID (`sync_store` keeps the
cursor), and caps each run (500 messages, 64 KB body, 7-day window). `email.send` APPENDs a
copy to the Sent folder when IMAP is set; that is the only mailbox write.
Register a tool that returns outside content with `@tool(..., untrusted=True)`: its output is
wrapped in `<untrusted>` tags and any `action` tool asked for later in the same turn waits
for owner approval (`core/tools/untrusted.py`). Jobs with a schedule get a **Schedules**
section (time zone + one field per job) on the admin bot tab.

## First-boot setup is core, not an extension
Every bot starts at `/setup` until `/data` holds a configuration. The **bot admin**
creates the bot-admin login, picks the LLM provider + model, enters the LLM key, and
enters the tool credentials the bot's `connectors` declare, then any bot steps under
`wizard`, then a self-test. Keys are stored encrypted in the one SQLite DB under `/data`.
A bot can add steps but cannot skip or replace the core flow. The GVS operator
login (`cli/gvs-root`, default private key `~/.ssh/gvs_root` on Mike's machines)
is GVS-only and is not part of `/setup`.

## Connectivity
MCP (`/mcp`) is the only general external interface. There is
no general REST API, no `/openapi.json`, `/docs` or `/redoc`. The web UI's own
session-authenticated pages and `/health` are the only other routes. A bot may add a
per-integration inbound webhook (for example Twilio) under `/r/<slug>/` only when that
integration needs one, and it must verify the sender's signature (for example
`X-Twilio-Signature`, or an HMAC with a replay window). Anything else new that is external
goes through MCP, or needs a new, reviewed security model.

A `services/*.py` `router` is for such a webhook or a page for the bot admin; it is not
a place for a general JSON API. Add-on routes are **default-deny**: core requires the
bot-admin session on every one (others get 404). Three levels, chosen per route
with a decorator under the route decorator:

| Level | Mark | Who gets in |
|---|---|---|
| admin | nothing (default) | bot admin / GVS session; everyone else 404 |
| user | `from core.sdk import user_level`, `@user_level` | follows **Who can use this bot?**: anyone when no login is required, otherwise signed-in users (and admins); logged-out browsers go to `/login?next=…`, other clients get 401 |
| public | `from core.sdk import public`, `@public` | always, whatever the policy; only for signature-verified webhooks (never a page for people) |

Use `@user_level` for pages people use (Front Desk's ticket board, Manuals' search);
keep admin-only pages unmarked.

## MCP
MCP ships in the core at `/mcp`. A bot does not edit `core/`. To offer extra
tools to an assistant, set `expose=["mcp"]` on the tool and list the name in
`bot.yaml`:

```yaml
mcp: { expose: [ask, search, list_items, email.send] }
```

`email.send` is only offered when the bot declares email (`email.send` in
`tools_allowed` or an `smtp` connector); otherwise it is never listed or run, and the
setup step and admin Email tab are hidden too.

Default expose is `ask`, `search`, `list_items`. Bad names fail the schema
check.

## GHCR (one-time, Mike)

The `publish` job in `.github/workflows/publish.yml` pushes
`ghcr.io/goldvalleysolutions/core-bot` (`sha-<7>` and `X.Y`) on push to `test`
when `GHCR_PUBLISH_ENABLED=true`. Actions has no REST API for package visibility;
do not add a visibility step (it would fail the publish).

Once, in GitHub → Packages → **core-bot**:

1. **Visibility** = Private
2. **Manage Actions access** — grant **read** to the four bot repos:
   `gvs-hello-bot`, `gvs-inbox-assistant-bot`, `gvs-front-desk-bot`,
   `gvs-manuals-expert-bot`

## Storage
Everything the core saves lives in **one** SQLite file, `/data/bot.db`: settings,
encrypted secrets, role and skill edits, memory (short-term, long-term summaries, user
facts), chat history and logs. On first boot the image's `role.md` and
`skills/*/SKILL.md` are seeded into that DB so later edits apply without a rebuild.
