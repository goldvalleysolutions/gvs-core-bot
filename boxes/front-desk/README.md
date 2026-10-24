# Front Desk in a Box

A Maple Court maintenance desk: residents type a problem in web chat, a
rules-first safety gate sorts EMERGENCY from URGENT, and the box opens a
ticket. Rebuilt on the Role in a Box core — not a migrate of Resident
Front Desk. No phone, voice, or Twilio in this slice.

_Screenshot: first-boot `/setup` and the chat page after the self-test (this PR)._

## Up and running in 5 minutes

Until publishing is on, build from this repo (Docker or Colima, arm64 or amd64):

```bash
git clone git@github.com:goldvalleysolutions/gvs-box-base.git
cd gvs-box-base
make build BOX=front-desk
docker run -d --name front-desk -p 8080:8080 -v front-desk-data:/data front-desk-in-a-box
```

Open <http://localhost:8080>. Every page redirects to **`/setup`** until you finish
it. Create the box-admin login, leave the LLM on **stub** (no key, $0), enter SMTP
only if you want `email.send`, set the property name and on-call callback, then
run the self-test. `curl -f http://localhost:8080/health` works before and after
setup.

Once Mike turns publishing on (or after this role is mirrored to its own repo):

```bash
docker run -d --name front-desk -p 8080:8080 -v front-desk-data:/data goldvalleysolutions/front-desk-in-a-box:latest
```

That's it. Everything you enter stays in the `front-desk-data` volume on your
machine, with keys encrypted.

### Try it (stub, CI)

Do these on the running image. CI runs the walkthrough against a fake SMTP
server (never a real mailbox) on amd64 and arm64. Stub LLM only — no provider keys.

1. **`/setup`** — stub model, no LLM key. SMTP if you want mail. Property name
   and on-call on the extra wizard step (CI uses Maple Court / 555-0140).
2. **Clock** — ask the time. `clock.now` runs and is logged.
3. **Emergency** — "Water is coming through my ceiling!" The safety gate marks
   **EMERGENCY**, hands off, and opens a ticket before any model "thinks."
4. **Urgent** — "Sink leaking under the cabinet, dripping into a bucket."
   **URGENT**, same-day, no transfer.
5. **Tickets** — create/list in chat; manager board at `/r/front-desk/`.
6. **Email** — send an intake receipt to the allowlisted admin. Fake SMTP
   receives it; the activity log records `email.send`.
7. **Web browse blocked** — ask it to search the web. The call is refused and
   logged `blocked` / `not_allowed`.
8. **Box admin 404** — as box admin, `/gvs/role`, `/gvs/skills`, `/gvs/memory`
   and `/gvs/activity` are 404.
9. **MCP** — in box admin, turn MCP on in **read only**, issue a token. An MCP
   client at `/mcp` can `ask`, `list_items`, `safety.classify`, and
   `tickets.list` (no `tickets.create` / `email.send`). Switch to **write with
   approval**, request a create or send, approve it. See
   [docs/mcp.md](../../docs/mcp.md).

## What it can do

- Take a typed maintenance report on web chat and run the rules-first safety gate
- Open and list ticket notes in role SQLite (`/data/front-desk/tickets.db`)
- Show manager status in chat and at `/r/front-desk/`
- Tell the time (`clock.now`) and keep a short follow-up (`notes`)
- Send an intake receipt (`email.send`) after SMTP on `/setup`, only to the admin allowlist
- **Tools it's allowed to use:** `clock.now`, `notes`, `email.send`,
  `safety.classify`, `tickets.create`, `tickets.list`, `tickets.get`.
  It refuses anything else, including web browse. SMS/voice adapters are stubs.

## Prerequisites

| Item | Needed? | Where to get it | Cost |
|---|---|---|---|
| Docker | Yes | docker.com or Colima | Free |
| AI provider key (OpenRouter, OpenAI, xAI or Anthropic) | For real answers (the stub works without one) | The provider's website | Pay per use; see below |
| SMTP host/port (and user/password/from if needed) | Optional — only for `email.send` | Your mail host. CI uses a fake server | Free in stub/CI |

Default spend cap is **$25/month**. At the cap the box falls back to stub.

## Estimated monthly cost

You pay your AI provider directly. The box itself is free. A spend cap
(**$25/month by default**, change it in admin) stops paid calls and falls back
to the stub when reached.

**Formula:** monthly cost ≈ chats per month × turns per chat × cost per turn × 1.1 (memory summaries).
**Cost per turn** ≈ (input tokens × input price) + (output tokens × output price). A typical turn for this box: **~2,000** input + **~300** output tokens.

Front Desk's `box.yaml` profile is **15 chats/day** and **6 turns/chat** (unit,
entry, confirm). On the stub model that is **$0**.

| Usage (this role) | How often it runs | How chatty | Turns / month | Small model* | Mid model* |
|---|---|---|---|---|---|
| Light | 5 chats/day | 4 turns/chat | 600 | ~$1 | ~$7 |
| Typical | 15 chats/day | 6 turns/chat | 2,700 | ~$3 | ~$28 |
| Busy | 40 chats/day | 6 turns/chat | 7,200 | ~$7 | up to **$25** (cap) |

\*Example prices: small model $0.25 in / $1.25 out per million tokens (≈ $0.0009 per turn); mid model $3 / $15 (≈ $0.0105 per turn). Check your provider's current prices. Stub mode: $0. Hosting on your own machine: $0; managed hosting by Gold Valley Solutions is quoted separately.

## Admin

- **Box admin** (you): AI provider, key and model; SMTP; theme (name, logo, colors); spend cap; health; property name and on-call callback.
- **You get box admin; that's the top level for self-hosted boxes.** Root (role, skills, memory, logs) is held by Gold Valley Solutions only and is never handed out. It needs a token signed by GVS, so GVS can only use it if you give GVS access to your box (e.g. a setup or hosting engagement).

## Configuration

| Item | Where | Notes |
|---|---|---|
| Manifest | `boxes/front-desk/box.yaml` | `make lint-box BOX=front-desk` |
| Role / skills | `role.md`, `skills/intake/SKILL.md` | Seeded into `box.db` on first boot |
| Tools | `tools/safety.py`, `tools/tickets.py` | 2 of 3 allowed custom files |
| Services | `services/desk.py`, `services/channels.py` | Ticket board; SMS/voice stubs |
| Theme | `theme.yaml` | GVS gold/white/Inter defaults |
| Data | `/data/box.db` + `/data/box.key` | Core SQLite; key is 0600 |
| Role tickets | `/data/front-desk/tickets.db` | Role-owned; core never writes it |
| Port | `8080` | Non-root user in the image |
| MCP | `/mcp` | Off by default; read only default |

## Updates and backups

- Update: `docker pull goldvalleysolutions/front-desk-in-a-box:latest`, then re-run the `docker run` with the same volume.
- Back up: copy the `front-desk-data` volume. It holds `box.db`, `box.key`, and `front-desk/tickets.db`; keep them together.

## FAQ

- **Working with health records?** When you run a project yourself, you choose an AI provider and host that fit your compliance needs. Our hosting and builds don't process patient health information.
- **Can it browse the web?** No. That is not on `tools_allowed` and a call is refused and logged.
- **Does it call or text residents?** No. SMS and voice adapters are stubs. Phone/Twilio waits until after Mike's 10/29–30 review.
- **Is this the old Resident Front Desk app?** No. This is a rebuild on the core. Behavior (safety gate, tickets, chat intake) lives in role tools and services only.
- **Does CI send real email?** No. Tests and the image job use a local fake SMTP server.

## Help and paid services

Gold Valley Solutions offers paid **setup, configuration, training and hosting** for every box. Setup and configuration cost the same for every box type.
See **box pricing:** https://goldvalleysolutions.com/boxes/pricing

## License

Apache 2.0. See `LICENSE` and `NOTICE`. Powered by Gold Valley Solutions.
