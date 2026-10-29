# AGENTS.md: rules for anyone (human or bot) changing this repo

`gvs-bot-core` is the **Gold Valley Bots** core ("One job each"): a stable base
image, `ghcr.io/goldvalleysolutions/bot-core:<X.Y.Z>` (also tagged `X.Y` and
`sha-<7>`; never `latest`). Each product is a "[Job] Bot" in its own repo,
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

## Storage
**One** SQLite DB (`/data/bot.db`) holds everything the core saves: settings,
encrypted secrets, role and skill edits, memory, chat history and logs. Image `role.md`
and `skills/*/SKILL.md` are seeded into that DB on first boot. Do not add a second store.

## Code rules
1. **Small modules.** Core code lives in
   `core/{sdk,plugins,config,setup,loop,llm,tools,memory,admin,auth,ui,store,services,api,mcp}/` plus `core/app.py`. One job per module; split a file before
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
- Merge to `test` only after the four-lens review is all PASS and CI is green.
- **Only Mike merges `test` -> `main`**, and nobody else commits to `main`.
- `release.yml` is **hard-gated off**: on `main` it always does a multi-arch dry-run build, and
  pushes to Docker Hub (`X.Y.Z`, `X.Y`) + creates GitHub release `vX.Y.Z` only when
  Mike sets the repo variable `PUBLISH_ENABLED=true` (plus `DOCKERHUB_NAMESPACE` and the
  `DOCKERHUB_USERNAME` / `DOCKERHUB_TOKEN` secrets). Never flip it yourself. Nothing goes
  to Docker Hub until then. **Never `latest`.**
- GHCR (`ghcr.io/goldvalleysolutions/bot-core`, tags `sha-*` and `X.Y`) is the `publish`
  job in `ci.yml`: push to `test` after lint/test/docker/gitleaks/audit, only when
  Mike sets `GHCR_PUBLISH_ENABLED=true`. `packages: write` is on that job only.
  The package is private (one-time GitHub UI: Visibility=Private + Manage Actions
  access for the four bot repos; see [docs/extending.md](docs/extending.md)).
- Bump `VERSION` to release; keep `ARG CORE` and `core:` in bot manifests in step (tests check).
- Fill in the build-report table in the PR template with real evidence (CI links, command
  output). The reviewer or CI provides the evidence, not the builder's say-so.

## CI minutes
Account minutes are scarce. Every workflow in this repo follows the CI minutes standard:
1. `timeout-minutes` 10–15 on every job.
2. `concurrency: group ${{ github.workflow }}-${{ github.ref }}` with `cancel-in-progress: true`
   (PRs and `main`). Push to `test` does not cancel in-progress runs; the GHCR `publish`
   job has its own group with `cancel-in-progress: false` so a push is not cut off.
3. `push` only on `main` and `test`. `pull_request` types `[ready_for_review, synchronize, labeled]`
   with `if: !github.event.pull_request.draft || contains(labels,'run-ci')`. `workflow_dispatch`
   allowed. No duplicate push+PR runs. `paths-ignore: docs/**, **/*.md`.
4. Fast **lint** job first; test / docker / e2e `needs: lint`.
5. Docker builds use `docker/build-push-action` with `cache-from` / `cache-to` `type=gha`.
6. Drafts and agent review rounds run checks **locally**; mark the PR ready once.

## Commands
`make install` · `make lint` · `make test` · `make lint-bot BOT=tests/fixtures/sample-bot` · `make audit` ·
`make secrets` · `make build` · `make smoke` · `make lock` ·
`make new-bot SLUG=<slug>` (`python scripts/new_bot.py <slug>`) · `make scaffold-smoke` ·
`make mcp-e2e`
