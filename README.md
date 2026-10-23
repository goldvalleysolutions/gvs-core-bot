# gvs-box-base: the Role in a Box core

**Role in a Box** bots each do one job, like a member of staff: a specific role, only the tools
for that job, memory, and a two-level admin. This repo is the shared core image
(`gvs-box-base`) that every **[Role] in a Box** product builds on. **Hello in a Box**
(`boxes/hello/`), a tiny café greeter, proves it works.

> **Status: PR 3a MCP adapter, private repo.** `/setup`, chat, box admin, the GVS signed-token
> login (`cli/gvs-root`), REST + OpenAPI, MCP at `/mcp` (off by default), and `/health` are in
> this build. **There is no public Docker Hub image yet.** It is published only after Mike
> merges `test` into `main` *and* turns publishing on (`PUBLISH_ENABLED`). Until then, build
> it locally. Images publish as `goldvalleysolutions/<slug>-in-a-box`.

_Screenshot: coming in PR 3._

## Quick start

Until publishing is enabled, build it yourself (Docker or Colima, arm64 or amd64):

```bash
git clone git@github.com:goldvalleysolutions/gvs-box-base.git
cd gvs-box-base
make build          # builds gvs-box-base:0.1.0 (+ :0.1), then hello-in-a-box FROM it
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

Once publishing is on, the same image is:

```bash
docker run -d -p 8080:8080 -v hello-data:/data goldvalleysolutions/hello-in-a-box
```

## Prerequisites for live mode

The stub model needs nothing and costs $0. For live mode, enter one of these on `/setup`
(or later in admin). Default spend cap is **$25/month** (box admin may override); at the
cap the box falls back to the stub model.

| Provider | Where to get a key | Cost |
|---|---|---|
| Anthropic | console.anthropic.com | Pay per use, capped by the box's monthly spend cap |
| OpenAI-compatible (OpenAI, OpenRouter, xAI) | the vendor's console | Pay per use, capped by the box's monthly spend cap |

Keys are stored only in your box's `/data` volume: never in the image, the repo or CI.

## Admin levels

| | Box admin (client staff) | GVS operator (signed token) |
|---|---|---|
| LLM provider, model, API key | ✅ | ✅ |
| Tool / connector credentials | ✅ | ✅ |
| Theme, spend cap, health, approvals, MCP | ✅ | ✅ |
| Role, skills, allowed tools | ❌ | ✅ |
| Memory, activity logs, chats, users | ❌ | ✅ |

Box admin is created on the first-boot `/setup` screen. The GVS operator login is
GVS-only: `cli/gvs-root login <box-url> --box-id <id>` signs a short-lived Ed25519
token (at most 15 minutes, one-time nonce, bound to that box) against the public
key shipped in the image (`keys/gvs_root.pub`). The CLI reads `~/.ssh/gvs_root` on
Mike's machines (`--key` to override). There is no password for that login and no
self-hoster key option. Clients never see it; `/setup` does not create it.

A **Powered by Gold Valley Solutions** footer always shows and cannot be hidden.

## Configuration

| Item | Where | Notes |
|---|---|---|
| Box manifest | `boxes/<slug>/box.yaml` | Validated by `make lint-box BOX=<slug>` against `schema/box.schema.json` |
| Images | `goldvalleysolutions/gvs-box-base`, `goldvalleysolutions/<slug>-in-a-box` | Role images build `FROM` a pinned core `X.Y` (`ARG CORE`, `core:` in `box.yaml`); see [docs/extending.md](docs/extending.md) |
| Data | `/data/box.db` + `/data/box.key` | **One** SQLite DB for settings, encrypted secrets, role/skill edits, memory, chat history and logs. Master key is 0600. Image role and skill files are seeded into it on first boot. Delete the volume to start over |
| Port | `8080` | Runs as a non-root user |
| API | `/docs` | REST + OpenAPI (FastAPI) |
| MCP | `/mcp` | Off by default; box-admin token; [docs/mcp.md](docs/mcp.md) |
| Spend cap | box admin | Default $25/month; override in admin; fallback to stub at the cap |
| Version | `VERSION` | Drives image tags `X.Y.Z`, `X.Y`, `latest` |

## Development

```bash
git clone git@github.com:goldvalleysolutions/gvs-box-base.git && cd gvs-box-base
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

## Troubleshooting

**`docker run` exits 132 with no logs (Apple Silicon / Docker Desktop).** Exit 132 is SIGILL. `python` in the image is fine; `import cryptography.hazmat.bindings._rust` is what dies. cryptography 47+ Linux aarch64 wheels bundle OpenSSL 4.x, which executes the SVE instruction `cntb` when the VM advertises SVE. Docker Desktop's Linux VM (AppleHV) reports those features but does not implement them ([pyca/cryptography#14733](https://github.com/pyca/cryptography/issues/14733)). This image sets `OPENSSL_armcap=0` so OpenSSL uses its generic ARM path. Rebuild with `make build`, or on an older image pass `-e OPENSSL_armcap=0`.

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). © 2026 Gold Valley Solutions LLC.
