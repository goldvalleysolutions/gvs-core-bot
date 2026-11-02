# {{NAME}}

A starter Gold Valley Bot created by `make new-bot SLUG={{SLUG}}`. Replace this line with what the bot does, in plain words.

## What it is

{{NAME}} is a starter bot: it greets visitors, tells the time (`clock.now`) and follows
a starter skill until you give it a real job. It refuses any tool not on its allowlist.
It is one Docker image built `FROM` Gold Valley Bot Core (core `{{CORE}}`), adding only
the `bot/` folder.

## Quick start

Only Docker is needed (Docker Desktop, Colima or Linux; amd64 or arm64), once the
image is published:

```bash
docker pull goldvalleysolutions/{{IMAGE}}:{{VERSION}}
docker run -d --name {{SLUG}} -p 8080:8080 -v {{SLUG}}-bot-data:/data goldvalleysolutions/{{IMAGE}}:{{VERSION}}
```

Open <http://localhost:8080> and complete setup (`/setup`: bot-admin login, LLM model,
self-test; the stub model needs no key). `curl -f http://localhost:8080/health` works
before and after setup. If host port 8080 is taken, change the left side, e.g. `-p 8081:8080`.

## Configuration

| Item | Value | Notes |
|---|---|---|
| Port | `8080` (container) | Map with `-p <host>:8080`; non-root user in the image |
| Volume | `/data` | `bot.db` + `bot.key`; back up both; delete the volume to start over |
| AI provider key | `/setup` or **Admin** | Stored encrypted in `/data`; spend cap defaults to $25/month |
| Manifest | `bot/bot.yaml` | Validate with `make lint-bot` |

## Repo contents

| Path | What is in it |
|---|---|
| `bot/` | The bot pack copied onto Core: `bot.yaml`, `role.md`, `skills/starter/`, `tools/`, `theme.yaml`, `demo/` |
| `Dockerfile` | `FROM` the pinned core image, then `COPY bot/ /bot/` |
| `Makefile` | `build`, `lint-bot`, `steps` |
| `.github/workflows/` | `ci.yml` (manual only) |

## Build and test from source

```bash
make build                       # {{IMAGE}}:local FROM the pinned core image
make lint-bot                    # validate bot/bot.yaml with the core image
make steps                       # walkthrough, once scripts/{{SLUG}}-steps.sh exists
docker run -d --name {{SLUG}} -p 8080:8080 -v {{SLUG}}-bot-data:/data {{IMAGE}}:local
```

To build against a locally built core: `make build` in gvs-core-bot, then
`make build CORE_IMAGE=core-bot:{{CORE}}` here.

## Versioning and releases

PRs go to `test`; only Mike merges `test` into `main`. Releases publish
`goldvalleysolutions/{{IMAGE}}` as `X.Y.Z` and `X.Y` (never `latest`). The version is
`version:` in `bot/bot.yaml` ({{VERSION}}); the core pin is `core:` there.

## License

Apache 2.0. See `LICENSE` and `NOTICE`. Powered by Gold Valley Solutions.
