# gvs-box-base: the Role in a Box core

**Role in a Box** bots each do one job, like a member of staff: a specific role, only the tools
for that job, memory, and a two-level admin. This repo is the shared core image
(`gvs-box-base`) that every **[Role] in a Box** product builds on. **Hello in a Box**
(`boxes/hello/`), a tiny café greeter, proves it works.

> **Status: PR 1 skeleton, private repo.** The images build, serve `GET /health` and send you
> to a placeholder `/setup` page; the setup forms, chat and admin arrive in PR 2 and PR 3.
> **There is no public Docker Hub image yet.** It is published only after Mike merges `test`
> into `main` *and* turns publishing on (`PUBLISH_ENABLED`). Until then, build it locally.

_Screenshot: coming in PR 3._

## Quick start

```bash
docker run -d -p 8080:8080 -v hello-data:/data <ns>/hello-in-a-box
```

Open <http://localhost:8080>. **The first thing you see is the setup screen** (`/setup`):
every page redirects there until setup is done. Create the root password, pick the LLM
provider and model (the stub model needs no key and costs $0), enter its key if it has one,
and enter any tool credentials this box needs. Keys are stored only in your `/data` volume,
encrypted, write-only and masked. Setup ends with a self-test. `curl -f http://localhost:8080/health` works before and after setup.

Until publishing is enabled, build it yourself (Docker or Colima, arm64 or amd64):

```bash
git clone git@github.com:mike-gvs/gvs-box-base.git
cd gvs-box-base
make build          # builds gvs-box-base:0.1.0 (+ :0.1), then hello-in-a-box FROM it
docker run -d -p 8080:8080 -v hello-data:/data hello-in-a-box
```

## Prerequisites for live mode

The stub model needs nothing and costs $0. For live mode, enter one of these on `/setup`
(or later in admin):

| Provider | Where to get a key | Cost |
|---|---|---|
| Anthropic | console.anthropic.com | Pay per use, capped by the box's monthly spend cap |
| OpenAI-compatible (OpenAI, OpenRouter, xAI) | the vendor's console | Pay per use, capped by the box's monthly spend cap |

Keys are stored only in your box's `/data` volume: never in the image, the repo or CI.

## Admin levels

| | Box admin (client staff) | Root (GVS / owner) |
|---|---|---|
| LLM provider, model, API key | ✅ | ✅ |
| Tool / connector credentials | ✅ | ✅ |
| Theme, spend cap, health | ✅ | ✅ |
| Role, skills, allowed tools | ❌ | ✅ |
| Memory, activity logs, chats, users | ❌ | ✅ |

Root is created on the first-boot `/setup` screen.

## Configuration

| Item | Where | Notes |
|---|---|---|
| Box manifest | `boxes/<slug>/box.yaml` | Validated by `make lint-box BOX=<slug>` against `schema/box.schema.json` |
| Images | `<ns>/gvs-box-base`, `<ns>/<slug>-in-a-box` | Role images build `FROM` a pinned core `X.Y` (`ARG CORE`, `core:` in `box.yaml`); see [docs/extending.md](docs/extending.md) |
| Setup state | `/data/setup.json`, `/data/secrets.enc`, `/data/keys/master.key` | Created by `/setup`; keys encrypted at rest with a per-box key (0600). Delete the volume to start over |
| Data | `/data` volume | SQLite by default; Postgres optional via `DATABASE_URL` (later PR) |
| Port | `8080` | Runs as a non-root user |
| Version | `VERSION` | Drives image tags `X.Y.Z`, `X.Y`, `latest` |

## Development

```bash
git clone git@github.com:mike-gvs/gvs-box-base.git && cd gvs-box-base
python3.12 -m venv .venv && . .venv/bin/activate
make install        # pinned, hash-checked dev dependencies
make check          # ruff + pytest + pip-audit + lint-box BOX=hello
make smoke          # docker build both images, run them, /health = 200 within 60 s
```

Building a new role: [docs/extending.md](docs/extending.md). Rules for contributors and bots:
[AGENTS.md](AGENTS.md). PRs go to `test`; only Mike merges `main`. Releases stay a dry run
until Mike enables publishing.

## FAQ

**Working with health records?** When you run a project yourself, you choose an AI provider and host that fit your compliance needs. Our hosting and builds don't process patient health information.

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). © 2026 Gold Valley Solutions LLC.
