# {{NAME}}

A starter Gold Valley Bot created by `new-bot {{SLUG}}`. Replace this one-line
description with what the bot does, in plain words.

_Screenshot: add `docs/screenshot.png` of first-boot `/setup` after you run it._

## Up and running in 5 minutes

Until publishing is on, build from a local core (Docker or Colima, arm64 or amd64):

```bash
# in gvs-bot-core
make build
# in this repo
make build CORE_IMAGE=bot-core:{{CORE}}
docker run -d --name {{SLUG}} -p 8080:8080 -v {{SLUG}}-bot-data:/data {{IMAGE}}
```

Open <http://localhost:8080>. Every page redirects to **`/setup`** until you finish
it. Create the bot-admin login, leave the LLM on **stub** (no key, $0), then run
the self-test. `curl -f http://localhost:8080/health` works before and after setup.

Once publishing is on:

```bash
docker run -d --name {{SLUG}} -p 8080:8080 -v {{SLUG}}-bot-data:/data goldvalleysolutions/{{IMAGE}}:{{VERSION}}
```

That's it. Everything you enter stays in the `{{SLUG}}-bot-data` volume on your
machine, with keys encrypted.

## What it can do

- Greet visitors as {{NAME}}
- Tell the time (`clock.now`)
- Follow the starter skill (replace it with the real job)
- **Tools it's allowed to use:** `clock.now`. It refuses anything else.

## Prerequisites

| Item | Needed? | Where to get it | Cost |
|---|---|---|---|
| Docker | Yes | docker.com or Colima | Free |
| AI provider key (OpenRouter, OpenAI, xAI or Anthropic) | For real answers (the stub works without one) | The provider's website | Pay per use; see below |

Default spend cap is **$25/month**. At the cap the bot falls back to stub.

## Estimated monthly cost

You pay your AI provider directly. The bot itself is free. A spend cap
(**$25/month by default**, change it in admin) stops paid calls and falls back
to the stub when reached.

**Formula:** monthly cost ≈ chats per month × turns per chat × cost per turn × 1.1 (memory summaries).
**Cost per turn** ≈ (input tokens × input price) + (output tokens × output price). A typical turn for this bot: **~2,000** input + **~300** output tokens.

This starter's `bot.yaml` profile is **10 chats/day** and **4 turns/chat**. On
the stub model that is **$0**.

| Usage (this bot) | How often it runs | How chatty | Turns / month | Small model* | Mid model* |
|---|---|---|---|---|---|
| Light | 10 chats/day | 4 turns/chat | 1,200 | ~$1 | ~$14 |
| Typical | 40 chats/day | 6 turns/chat | 7,200 | ~$7 | ~$83 |
| Busy | 150 runs/day | 2 turns/run | 9,000 | ~$9 | ~$104 |

\*Example prices: small model $0.25 in / $1.25 out per million tokens (≈ $0.0009 per turn); mid model $3 / $15 (≈ $0.0105 per turn). Check your provider's current prices. Stub mode: $0. Hosting on your own machine: $0; managed hosting by Gold Valley Solutions is quoted separately.

## Admin

- **Bot admin** (you): AI provider, key and model; tool credentials; theme (name, logo, colors); spend cap; health.
- **You get bot admin; that's the top level for self-hosted bots.** Root (role, skills, memory, logs) is held by Gold Valley Solutions only and is never handed out. It needs a token signed by GVS, so GVS can only use it if you give GVS access to your bot (e.g. a setup or hosting engagement).

## Configuration

| Item | Where | Notes |
|---|---|---|
| Manifest | `bot/bot.yaml` | `make lint-bot` |
| Role / skills | `bot/role.md`, `bot/skills/starter/SKILL.md` | Seeded into `bot.db` on first boot |
| Tools | `bot/tools/` | Empty on day one; add 0–3 `*.py` files |
| Theme | `bot/theme.yaml` | GVS gold/white/Inter defaults |
| Data | `/data/bot.db` + `/data/bot.key` | One SQLite DB; key is 0600 |
| Port | `8080` | Non-root user in the image |

## Updates and backups

- Update: `docker pull goldvalleysolutions/{{IMAGE}}:{{VERSION}}`, then re-run the `docker run` with the same volume.
- Back up: copy the `{{SLUG}}-bot-data` volume. It holds `bot.db` and the key file `bot.key`; keep both.

## FAQ

- **Working with health records?** When you run a project yourself, you choose an AI provider and host that fit your compliance needs. Our hosting and builds don't process patient health information.
- **Can it browse the web?** No. That is not on `tools_allowed` and a call is refused and logged.
- **Does this starter send email?** No, and its setup and admin pages show no email step or tab. If the job needs mail, add `email.send` to `tools_allowed` and an `smtp` entry under `connectors` in `bot.yaml`; the mail-server step then appears on `/setup`. CI stays stub-only.
- **How do I turn this into a real bot?** Edit `bot/role.md`, replace `bot/skills/starter/`, add tools, then `make lint-bot` and `make build`.

## Help and paid services

Gold Valley Solutions offers paid **setup, configuration, training and hosting** for every bot. Setup and configuration cost the same for every bot type.
See **Gold Valley Bots pricing:** https://goldvalleysolutions.com/

## License

Apache 2.0. See `LICENSE` and `NOTICE`. Powered by Gold Valley Solutions.
