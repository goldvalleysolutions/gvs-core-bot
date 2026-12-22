# AGENTS.md: rules for anyone (human or bot) changing this repo

## Software factory

This repo uses the gvs-factory plugin (`factory@gvs-factory`). Start with `/factory-help`.
If `.factory/` isn't here yet, run `/factory-initialize` first, with Gold Valley's answers from
gvs-factory's `docs/adopt.md`. If the plugin isn't installed, stop and say so. Don't work around the
factory's gates.

The repo's factory profile is `.factory/`:
- standards in `.factory/knowledge/`, with Gold Valley's shared standards in `.factory/knowledge/shared/`;
- settings in `.factory/config.yaml` and `.factory/merge-policy.yaml`.

Change standards and settings only through `/factory-update`. Pull requests target `test`; only the
human merges `test` into `main`.

`gvs-core-bot` is the **Gold Valley Bots** core ("Gold Valley Bots. One job each."): a stable base
image, `goldvalleysolutions/core-bot:<X.Y.Z>` on Docker Hub (also tagged `X.Y`;
never `latest`). Each product is a "[Job] Bot" in its own repo,
image `<ns>/<slug>-bot`, that builds `FROM` a pinned core version (`ARG CORE` +
`core:` in `bot.yaml`) and extends it only through the extension points in
`core/sdk/` ([docs/extending.md](docs/extending.md)): the `/bot` folder (role,
skills, theme, demo), tools, services, connectors, setup steps and admin panels.
Core CI uses a tiny fixture at `tests/fixtures/sample-bot/` so it never needs a
real product bot. Product bots live in `gvs-hello-bot`, `gvs-inbox-assistant-bot`,
`gvs-front-desk-bot`, and `gvs-manuals-expert-bot`. Standard: `bot-standard.md`
(B1-B6).

## First thing a user sees: `/setup`
First-boot setup is a **core flow** (`core/setup/`). With no configuration in `/data`, every
route except `/health`, OpenAPI docs and static assets redirects to `/setup`. The **bot
admin** (not root) creates the bot-admin login, picks the LLM provider and model, enters
its key, and enters the tool credentials the bot's `bot.yaml` declares, then a self-test.
Keys are stored encrypted in the one SQLite DB under `/data`, write-only and masked in the
UI. Never add a route that bypasses this, and keep `/health` working on a fresh volume.

The GVS operator login is GVS-only, invisible to clients, **no password** and **no
self-hoster key option**. It authenticates with a GVS-signed short-lived Ed25519 token
(at most 15 minutes, bot-bound, one-time nonce) verified against `keys/gvs_root.pub`
(`core/auth/token.py`, CLI `cli/gvs-root`, default private key `~/.ssh/gvs_root`).

## Connectivity: MCP is the only external interface
MCP (`/mcp`) is the only general external interface. There is
no general REST API, no `/openapi.json`, `/docs` or `/redoc`. The web UI's own
session-authenticated pages and `/health` are the only other routes. A bot may add a
per-integration inbound webhook (for example Twilio) under `/r/<slug>/` only when that
integration needs one, and it must verify the sender's signature (for example
`X-Twilio-Signature`, or an HMAC with a replay window). Anything else new that is external
goes through MCP, or needs a new, reviewed security model.
Bot add-on routes under `/r/<slug>/` require the bot-admin session by default; `@user_level`
(`core.sdk.user_level`) follows the bot's access policy (Anyone / Signed-in users only) and
`@public` (`core.sdk.public`) is only for signature-verified webhooks. The admin panel always
needs the admin sign-in. Never add a `/api/...` route, re-enable FastAPI's `openapi_url`, `docs_url` or `redoc_url`,
or add token auth outside MCP. Tests (`tests/test_services.py::test_no_public_rest_api`)
hold the line.

## Storage
**One** SQLite DB (`/data/bot.db`) holds everything the core saves: settings,
encrypted secrets, role and skill edits, memory, chat history and logs. Image `role.md`
and `skills/*/SKILL.md` are seeded into that DB on first boot. Do not add a second store.
Chats live in `conversations` (owner = `gvs_uid` or `admin:<username>`) and
`messages.conversation_id`; every read/delete takes the owner (others get 404). The
model's transcript context is the open conversation; facts, summaries and lessons stay
per user (owner). Retention (`retention_*_days` settings) runs in-process daily.

## Scheduled jobs
Bot `jobs` (`core.sdk.jobs.Job` in `/bot/services/*.py`) run in-process via `core/jobs/`, in
the bot's `timezone` setting. Schedules are editable at run time (`jobs.<name>.schedule`),
`run_now()` triggers one on demand, a job never overlaps itself, errors are logged and never
crash the app, and shutdown waits briefly then cancels. Do not add a second scheduler.
The admin bot tab edits each job's schedule and the `timezone`.

## Mail
The IMAP connector (`core/tools/imap.py`) is read-only: never add flag, move, delete or
expunge calls. The only mailbox write is `email.send`'s APPEND to Sent. Tools returning
outside content use `untrusted=True` (`core/tools/untrusted.py`); tests use
`tests/fakeimap.py` and `tests/fakesmtp.py`, never a real mailbox.

## Code rules
1. **Small modules.** Core code lives in
   `core/{sdk,plugins,jobs,config,setup,loop,llm,tools,memory,admin,auth,ui,store,services,api,mcp,pdf}/` plus `core/app.py`. One job per module; split a file before
   it passes ~300 lines. Keep core Python (excluding tests) at or under ~3,000 lines (`cloc core/`).
2. **One config loader.** Settings, `VERSION` and `bot.yaml` are read only through
   `core/config/`. No other module reads env vars or config files directly.
3. **No bot-repo code in core.** `core/` never imports from a bot checkout and never
   hard-codes a bot name. Bot behavior comes from `/bot` through the extension points.
4. **One LLM interface.** Every adapter implements `core.llm.base.LLMAdapter`, one module each
   (`stub` default, `openai_compat` by `base_url`, `anthropic`). No vendor SDKs unless agreed in a PR.
5. **A test per module.** Every module in `core/` has a test in `tests/`. New behavior ships
   with its test in the same PR.
6. **CI is stub-only.** Tests and CI use the stub model and stub connectors, with HTTP mocked.
   No provider keys in CI, env files, GitHub secrets or the repo; no paid calls. Provider keys
   exist only in a running bot's `/data`, entered by its user on `/setup`.
7. **Audits at 0.** `make lint`, `make test`, `make audit` (pip-audit) and gitleaks must all be
   clean. Fix or upgrade; never add ignores to get green without a written reason in the PR.
8. **No secrets.** Never commit keys, tokens, passwords or `.env` files. Manifests list secret
   *names* only; values live encrypted in the bot's `/data` SQLite DB at run time.
9. **Pinned everything.** Python deps are pinned in `pyproject.toml` and locked with hashes in
   `requirements*.txt` (`make lock`). GitHub Actions are pinned to a full commit SHA with a
   version comment. Bot images pin `CORE` (X.Y), never `latest`.
10. **No dependency on other GVS repos.** Code from ATeam, RFD or others is copied in as
    source (never a git, pip or image dependency). Keep the original copyright and license
    header in each copied file and list it in `NOTICE`.

## License
Apache License 2.0 (`LICENSE`, `NOTICE`), © 2026 Gold Valley Solutions LLC. New files need no
header; copied files keep theirs. The repo is private until launch.

## Git flow
- Branch from `test` (`feat/...`, `fix/...`), open the PR **to `test`**.
- Merge to `test` only after the factory's review has no open critical or high finding, and the Local
  verification block (or the factory gate's report) is PASS on the PR head.
- **Only Mike merges `test` -> `main`**, and nobody else commits to `main`.
- `release.yml`: **merging to `main` is the publish switch** (only Mike merges to `main`).
  On push to `main` it builds multi-arch and pushes `goldvalleysolutions/core-bot`
  (`X.Y.Z`, `X.Y`), verifies both arches and creates GitHub release `vX.Y.Z`, when the
  `DOCKERHUB_USERNAME` / `DOCKERHUB_TOKEN` secrets exist and `vX.Y.Z` is not released yet;
  otherwise it builds only, with a notice (bump VERSION / which secret is missing).
  `workflow_dispatch` is always a dry run. No repo variables. **Never `latest`.**
- Docker Hub (`goldvalleysolutions/core-bot`, public) is the only core registry.
  There is no GHCR publish, and nobody needs `docker login` or a `read:packages`
  token to pull core or build a bot `FROM` it.
- Tools named in a bot's `approval_required` list (`bot.yaml`) never run straight from
  chat: they queue an inline approval card that only the bot admin / GVS operator decides
  (MCP: `approval_required` + `approvals.*`, see [docs/mcp.md](docs/mcp.md#approvals)).
- Bump `VERSION` to release; keep `ARG CORE` and `core:` in bot manifests in step (tests check).
- Fill in the build-report table in the PR template with real evidence (verify-local block, command
  output). The reviewer or CI provides the evidence, not the builder's say-so.

## CI minutes
Account minutes are scarce. This repo follows gvs-factory's CI minutes standard v2:
1. No PR-triggered CI. Before merge to `test`, run gvs-factory `scripts/verify-local.sh`
   (plus `make lint`, `make test`, `make audit`, `make secrets`, `make smoke`, `make mcp-e2e`)
   on the PR head and paste the Local verification block into the PR.
2. CI keeps only the gated `release.yml` and `dockerhub-description.yml` (both on
   `main`). Dependabot runs monthly, grouped, into `test`.
3. `timeout-minutes` 10–15 on every job; `concurrency` group per workflow and ref.
   `release.yml` is never cancelled mid-publish (`cancel-in-progress: false`).
4. Docker builds use `docker/build-push-action` with `cache-from` / `cache-to` `type=gha`.

## Commands
`make install` · `make lint` · `make test` · `make lint-bot BOT=tests/fixtures/sample-bot` · `make audit` ·
`make secrets` · `make build` · `make smoke` · `make lock` ·
`make new-bot SLUG=<slug>` (`python scripts/new_bot.py <slug>`) · `make scaffold-smoke` ·
`make mcp-e2e` · `make browsers` · `make e2e` · `make e2e-live`

## Browser e2e (required)
UI changes need a Playwright test in `tests/e2e/` that runs in both the `[desktop]` and
`[mobile]` projects. Use the stub model and the in-process provider fake
(`tests/e2e/fake_providers.py`); never a real key. `pytest -q`/`verify-local.sh` must pass
with the suite actually running (a skip because Chromium is missing is a gap to report).
Only `@pytest.mark.live` tests may call a real provider, opt-in via `GVS_E2E_LIVE=1`,
one cheap request, and they never log a key. Put the per-project pass counts in the
PR's Local verification block. Failure screenshots/traces: `tests/e2e/artifacts/`.

## Bot architecture rules (review gate)

Source: dev-team standard bot-architecture.md (Mike, Nov 1 2026).

1. **One image per bot.** Each bot ships as a single Docker Hub image. No compose file, no sidecar services, no separate database server, no complex config.
2. **Pull and run.** The user's whole setup is `docker pull` then `docker run`. Nothing is needed beyond Docker running: no cloning, no building, no exotic setup.
3. **Built on Core.** Every bot is `FROM` the common Bot Core (gvs-core-bot) image.
4. **Core + job layer.** A bot adds only what its job needs: role prompt, skills, tools, and the third-party integrations its job requires. Anything generic (chat, approvals, memory, admin, scheduling, storage, logging) belongs in Core.
5. **Same shape everywhere.** All bots share the same structure and patterns (the `bot/` pack: role.md, bot.yaml, skills/, tools/, theme). There are no one-off architectures.

For this repo: Core must provide everything generic so bots stay a thin job layer, and every bot image builds FROM this image.

Every bot plan and PR must pass this gate. The factory's reviewer checks it.
