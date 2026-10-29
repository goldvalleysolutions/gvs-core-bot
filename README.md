# Hello in a Box

A tiny café greeter that proves the **Role in a Box** core (`gvs-box-base`): one
image, first-boot `/setup`, memory, an allowlisted tool set, and the Gold Valley
Solutions theme. This repo builds the core image and the reference role
`hello-in-a-box`.

> **Status: B1 `new-box` scaffold + Inbox Assistant + Manuals Expert + Front Desk in `test`.** `/setup`,
> chat, box admin, the GVS signed-token login (`cli/gvs-root`), REST + OpenAPI,
> MCP at `/mcp` (off by default), and `/health` are in this build.
> `make new-box SLUG=<slug>` writes a ready `boxes/<slug>/` role. **Inbox
> Assistant** (`boxes/inbox-assistant/`) is the first product box from that
> scaffold; **Manuals Expert** (`boxes/manuals-expert/`) is the second.
> **Front Desk** (`boxes/front-desk/`) is the third — a rebuild on the core,
> not a Resident Front Desk migrate. **There is no public Docker Hub image
> yet.** It is published only after Mike merges `test` into `main` *and*
> turns publishing on (`PUBLISH_ENABLED`). Until then, build it locally. Images
> publish as `goldvalleysolutions/<slug>-in-a-box`.

_Screenshot: first-boot `/setup` and chat after the self-test (this PR)._

## Up and running in 5 minutes

Until publishing is on, build it yourself (Docker or Colima, arm64 or amd64):

```bash
git clone git@github.com:goldvalleysolutions/gvs-box-base.git
cd gvs-box-base
make build          # gvs-box-base:0.1.0 (+ :0.1), then hello-in-a-box FROM it
docker run -d -p 8080:8080 -v hello-data:/data hello-in-a-box
```

Open <http://localhost:8080>. **The first thing you see is the setup screen** (`/setup`):
every page redirects there until setup is done. The **box admin** creates the box-admin
login, picks the LLM provider and model (the stub model needs no key and costs $0),
enters its key if it has one, and enters any tool credentials this box needs (Hello:
SMTP host, port, user, password, from). Keys are stored encrypted in the box's `/data`
volume, write-only and masked. Setup ends with a self-test.
`curl -f http://localhost:8080/health` works before and after setup. The core API is
REST with OpenAPI at `/docs`. MCP is off until the box admin enables it at `/admin/mcp`
and issues a token; see [docs/mcp.md](docs/mcp.md) for what goes through MCP vs REST.

Once publishing is on:

```bash
docker run -d -p 8080:8080 -v hello-data:/data goldvalleysolutions/hello-in-a-box
```

The role README (`boxes/hello/README.md`) has Mike's try-it notes (steps 1–9).

## What it can do

- Greet visitors and answer five café FAQs
- `clock.now`, `hours.today`, `notes`, and `email.send` (after SMTP on `/setup`)
- Remember a name across `docker restart`
- Refuse web browsing; only `tools_allowed` tools run
- MCP at `/mcp` after the box admin turns it on and issues a token

## Prerequisites

The stub model needs nothing and costs $0. For live mode, enter a key on `/setup`
(Anthropic, OpenAI, OpenRouter, or xAI). Default spend cap is **$25/month**.
CI never holds a provider key. Email tests use a fake SMTP server.

## Estimated monthly cost

Hello's `box.yaml` profile is **10 chats/day** × **4 turns**. Stub = **$0**.
Live planning range $0.01–0.03/turn; the box falls back to stub at **$25**.

| How often | How chatty | Est. / month (live) | Notes |
|---|---|---|---|
| Light (2 chats/day) | Short (2 turns) | $0–2 | Under the cap |
| Typical (10 chats/day) | 4 turns | $5–15 | Hello `cost:` profile |
| Heavy (30 chats/day) | Long (8 turns) | up to **$25** | Then stub |
| Stub only | any | **$0** | CI and first boot |

## Admin

| | Box admin (client staff) | GVS operator (signed token) |
|---|---|---|
| LLM provider, model, API key | ✅ | ✅ |
| Tool / connector credentials | ✅ | ✅ |
| Theme, spend cap, health, approvals, MCP | ✅ | ✅ |
| Role, skills, allowed tools | ❌ 404 | ✅ |
| Memory, activity logs, chats, users | ❌ 404 | ✅ |

Box admin is created on `/setup`. The GVS operator login is `cli/gvs-root login`
(short-lived Ed25519 token, `keys/gvs_root.pub`). No password, no self-hoster
root. A **Powered by Gold Valley Solutions** footer always shows.

## Configuration

| Item | Where | Notes |
|---|---|---|
| Box manifest | `boxes/<slug>/box.yaml` | Validated by `make lint-box BOX=<slug>` against `schema/box.schema.json` |
| Images | `goldvalleysolutions/gvs-box-base`, `goldvalleysolutions/<slug>-in-a-box` | Role images build `FROM` a pinned core `X.Y` (`ARG CORE`, `core:` in `box.yaml`); see [docs/extending.md](docs/extending.md) |
| Data | `/data/box.db` + `/data/box.key` | **One** SQLite DB for settings, encrypted secrets, role/skill edits, memory, chat history and logs. Master key is 0600. Image role and skill files are seeded into it on first boot. Delete the volume to start over |
| Port | `8080` | Runs as a non-root user |
| API | `/reference` (chrome) · `/docs` (Swagger) | REST + OpenAPI (FastAPI) |
| MCP | `/mcp` | Off by default; box-admin token; [docs/mcp.md](docs/mcp.md) |
| Spend cap | box admin | Default $25/month; override in admin; fallback to stub at the cap |
| Version | `VERSION` | Drives image tags `X.Y.Z`, `X.Y`, `latest` |

## Updates and backups

`make build` (or pull a published tag). Back up `box.db` and `box.key`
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
See the [box pricing page](https://www.goldvalleysolutions.com/).

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
© 2026 Gold Valley Solutions LLC.

## Development

```bash
git clone git@github.com:goldvalleysolutions/gvs-box-base.git && cd gvs-box-base
python3.12 -m venv .venv && . .venv/bin/activate
make install        # pinned, hash-checked dev dependencies
make check          # ruff + pytest + pip-audit + lint-box BOX=hello
make smoke          # docker build both images, /health = 200 within 60 s
make hello-steps    # AC-13 against hello-in-a-box:local
make inbox-assistant-steps  # Inbox Assistant walkthrough (stub + fake SMTP + MCP)
make manuals-expert-steps   # Manuals Expert walkthrough (stub + MCP + REST)
make front-desk-steps        # Front Desk walkthrough (stub + fake SMTP + MCP)
make new-box SLUG=demo   # write boxes/demo/ (or: python scripts/new_box.py demo)
make lint-box BOX=inbox-assistant && make build BOX=inbox-assistant
make lint-box BOX=manuals-expert && make build BOX=manuals-expert
make lint-box BOX=front-desk && make build BOX=front-desk
make lint-box BOX=demo && make build BOX=demo
make scaffold-smoke # throwaway slug: lint, tests, image, /setup green
```

Building a new role: `make new-box SLUG=<slug>`, then
[docs/extending.md](docs/extending.md). MCP: [docs/mcp.md](docs/mcp.md).
Rules: [AGENTS.md](AGENTS.md). PRs go to `test`; only Mike merges `main`.
