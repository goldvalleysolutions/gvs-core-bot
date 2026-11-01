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
| Schedule | `daily HH:MM` or 5-field cron (`min hour day month weekday`, `*`, `a,b`, `a-b`, `*/n`; weekday 0-7, 0 and 7 = Sunday). If both day of month and weekday are set, both must match (AND, unlike standard cron's OR): `0 9 13 * 5` is only Friday the 13th. `off` or none = on demand only. A plain callable in `jobs` is on demand only |
| Timezone | Setting `timezone` (IANA name, e.g. `America/New_York`); default the container's local time |
| Edit at run time | Setting `jobs.<name>.schedule` overrides the `bot.yaml`/code default; picked up within ~20 s. Bad values (set directly) are logged and the code default is used. Changing `timezone` re-plans every job |
| On demand | `core.sdk.jobs.run_now("daily_brief")` (e.g. from a tool for "brief me"); returns `False` if unknown or already running |
| Function | `fn(ctx)` or `fn()`, sync (runs in a thread) or async; `ctx` is `JobContext(store, name, trigger)` |
| DST | Times are wall-clock in `timezone`. A time skipped at spring-forward (e.g. 02:30) runs once at the real time just after the gap (03:30); a time repeated at fall-back (01:30) runs once, on its first occurrence |
| Missed runs | No catch-up: runs missed while the bot was down are skipped; the next run is the next matching time after start |
| Shutdown | Running jobs get 10 s. Async jobs are then cancelled; sync (thread) jobs cannot be cancelled and keep running until they return or the process exits |
| Store in thread jobs | A sync job's `ctx.store` is its own connection to the same `bot.db`, so its transactions never mix with the app's |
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
Register a tool that returns outside content with `@tool(..., untrusted=True)`: its output
(and any error it raises) is wrapped in `<untrusted-NONCE>` tags with a random per-call nonce,
lookalike closing tags inside it (`< / untrusted`, `&lt;/untrusted&gt;`, full-width forms) are
defanged, and once it runs every `action` tool asked for later in the same turn waits for
owner approval (`core/tools/untrusted.py`).

> **MCP caveat.** The untrusted-content gate lives in the chat agent loop. On the MCP path
> in `write_without_approval` mode an outside client calls tools directly, so the injection
> guard does **not** apply there: an MCP client that reads mail and then calls an action is
> trusted to make that choice itself. Use `write_with_approval` if that is not acceptable.

**Mail network safety** (`core/tools/mailnet.py`). Passwords only travel over TLS with a
verified default SSL context: IMAP uses implicit TLS on 993 and requires STARTTLS on 143;
SMTP uses implicit TLS on 465 and requires STARTTLS on 587/25 (a failed STARTTLS is an
error, never skipped). Without TLS nothing is logged in. Only a sign-in-free SMTP relay may
send without STARTTLS when the server does not offer it: no password is sent and STARTTLS
is used whenever offered; the accepted residual risk is that message content travels in
plaintext if an attacker strips STARTTLS. Test connection, IMAP connect and SMTP sending
allow only ports 993/143 (IMAP) and 465/587/25 (SMTP) and refuse hosts resolving to loopback,
link-local, private, unique-local, CGNAT, multicast or cloud metadata addresses
(IPv4 embedded in ::ffff:, 6to4, NAT64 and Teredo addresses is checked too); errors only say "not allowed" or "couldn't connect".
For LAN or test relays on a non-standard port, **`MAIL_EXTRA_PORTS`** (comma-separated integers
1-65535; invalid entries are ignored with a warning) adds ports to that allow-list; it never
bypasses the address checks. Self-hosted LAN mail is legitimate: set **`MAIL_ALLOW_PRIVATE_HOSTS=1`** in the container
environment to allow private and loopback addresses (link-local 169.254.0.0/16 and fe80::/10 — which covers 169.254.169.254 and ECS
169.254.170.2 — plus 100.100.100.200, fd00:ec2::254 and multicast always stay refused). Jobs with a schedule get a **Schedules**
section (time zone + one field per job) on the admin bot tab.

## PDF text: `core.pdf`

Every bot gets the same hardened PDF text extraction. Don't write your own parser.

```python
from core.pdf import PdfExtractError, extract_pdf_text, extract_pdf_text_async

try:
    text = await extract_pdf_text_async(data, name=upload.filename)  # async routes
    # text = extract_pdf_text(data, name=...)                          # sync code
except PdfExtractError as err:
    return refuse(str(err))  # user-safe, names the file, e.g. "Could not read 'x.pdf': ..."
if not text.strip():  # scanned images have no text layer (no OCR)
    return refuse(f"No text found in '{upload.filename}'. Scanned images aren't supported.")
```

`extract_pdf_text(data: bytes, *, timeout=5.0, max_text=2*1024*1024, memory=512 MiB, name="") -> str`

- **Child process.** The parser runs in `python -m core.pdf.worker`. The PDF goes in on stdin and the text comes back on stdout.
  - A hard wall-clock `timeout` applies. On expiry the child is killed and reaped, so no zombies are left.
  - The child sets its own `RLIMIT_CPU` (`ceil(timeout)` s) and `RLIMIT_AS` (`memory`).
  - The child runs with a minimal environment (`PATH`, `LANG`), so the bot's API keys and other secrets are never visible to it.
  - At most `MAX_CHILDREN` children run at once, process-wide. The default is `min(cpu_count, 4)`, and `core.pdf.set_max_children(n)` changes it, but call it at startup only, before any extraction runs. When every slot is busy, a call waits up to 0.5 s and then raises `PdfExtractBusy`. A slot is held until its child ends, even if the async caller is cancelled.
  - The async variant runs on its own small thread pool (one thread per slot), not the shared default pool, so the event loop never blocks.
- **Errors.** Every error is a `PdfExtractError`, and its `str()` is safe to show to the user. Without a `name`, the message says "this PDF" instead of the file name. One example message per type:
  - `PdfExtractTimeout` (the time, CPU or memory limit was hit): "Could not read 'x.pdf': it is too large or complex to process. Try a smaller file, or split it into parts."
  - `PdfExtractTooLarge` (the streams inflate past 32 MB): "Could not read 'x.pdf': it is too large to process. Try a smaller file, or split it into parts."
  - `PdfExtractBusy` (every slot is in use): "Could not read 'x.pdf': the bot is busy processing other files, please try again in a moment."
  - `PdfExtractError`, the base class (damaged file or not a PDF): "Could not read 'x.pdf': the file looks damaged or isn't a standard PDF. Try saving or exporting it as a PDF again and re-upload it."
  - **Empty result.** An empty string is not an error. Scanned PDFs have no text layer, so check for empty text and refuse, for example "No text found in 'x.pdf'. Scanned images aren't supported."
  - Logs carry only the file name, never content.
- **Caps (per file).** 32 MB of inflated streams, 5000 streams (any stream after the 5000th is silently skipped, so its text is not returned), `max_text` characters (2 MiB by default), a 1 MB / 65,536-code budget shared by all ToUnicode CMaps, 32 hex digits per CMap destination, and a 128M-unit work budget.
  - Long kerned manuals with one string per glyph reach the 2 MiB text cap within the work budget, so the timeout is the CPU backstop.
- **Decoding.** Literal and hex strings in Tj/TJ/'/" are decoded through ToUnicode CMaps: Identity-H, bfchar, bfrange and arrays. Lone surrogates become U+FFFD. There is no OCR, so scanned PDFs give no text.
- **Not exported.** The in-process parser (`core.pdf.extract.pdf_text`, `core.pdf.cmap.parse_cmap`, `no_surrogates`) is not exported from `core.pdf`, because it has no timeout, rlimits or concurrency limit. It is only for core's own unit tests, and bots must not call it.

Section and heading logic (for example "Section 4: ..." becoming a heading) belongs in the bot.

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
