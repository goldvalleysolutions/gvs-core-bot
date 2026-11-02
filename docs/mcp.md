# MCP: the bot's only external interface

Every bot can be reached by an AI assistant over **MCP** at `/mcp` (Streamable HTTP).
**Connectivity rule.** MCP (`/mcp`) is the only general external interface. There is
no general REST API, no `/openapi.json`, `/docs` or `/redoc`. The web UI's own
session-authenticated pages and `/health` are the only other routes. A bot may add a
per-integration inbound webhook (for example Twilio) under `/r/<slug>/` only when that
integration needs one, and it must verify the sender's signature (for example
`X-Twilio-Signature`, or an HMAC with a replay window). Anything else new that is external
goes through MCP, or needs a new, reviewed security model.

MCP is **off by default**. The bot admin ticks **Advanced settings**, opens the **MCP**
tab, sets **Access** (Off, Read only, Read + write with approval, Read + write with no
approval) and adds a token (shown once, stored hashed). An MCP token cannot open admin,
and an admin session cannot call `/mcp`.

## What goes where

| Use | Web UI (session) | MCP (`/mcp`) |
|---|---|---|
| Web chat (the bot's own UI) | ✅ | — |
| Admin screens (bot admin; GVS operator) | ✅ | ❌ never |
| Setup (`/setup`) and credentials, API keys, SMTP | ✅ | ❌ never |
| Settings, theme, spend cap, MCP access, tokens | ✅ | ❌ never |
| Role, skills, memory, logs (GVS operator) | ✅ (operator only) | ❌ never |
| Inbound webhooks for one integration (e.g. Twilio) | per-bot `/r/<slug>/` route marked `@public`, signature verified | — |
| AI assistant **asks** the bot a question | — | ✅ `ask` |
| AI assistant **looks things up** (skills / FAQ / role data) | — | ✅ `search` (+ bot tools) |
| AI assistant **lists items** (e.g. notes; bot collections) | — | ✅ `list_items` |
| AI assistant **requests an action** (send, change data) | — | Depends on **MCP mode**: hidden in *read only* (default); returns `approval_required` in *write with approval*; runs directly in *write without approval* |
| Check a requested action | Inline card in its chat; Chat badge + **Needs approval** sidebar group | ✅ `get_request` (write modes only) |
| Approve / deny / list pending actions | Inline card (bot admin) | ✅ `approvals.approve`, `approvals.deny`, `approvals.list` (only for a token whose effective mode is *write without approval*) |

**Rule:** MCP is a user-level door, like web chat. Admin, operator, keys and
settings have no MCP tool and no MCP route. Secrets never enter a prompt.

## Modes

| Mode | Action tools over MCP |
|---|---|
| **Read only** (default) | Not listed in `tools/list` and not callable. An `ask` cannot trigger them: the agent loop gets only read tools. |
| **Write with approval** | Listed. A call returns `approval_required` and runs only after it is approved. |
| **Write without approval** | Listed and run directly, still behind `tools_allowed`, the email allowlist, 10 sends/hour, the $25 cap and the activity log. |

Each token has a **scope** (default *Same as bot access*) and an **expiry** (7, 30, 90,
365 days or never; adjustable later). A scope can only narrow the bot's access, never
widen it, so a mode change still applies to every token at once. Expired or revoked
tokens get 401.

## Approvals

An action that needs approval does not run. It returns a structured result:

```json
{"status": "approval_required", "approval_id": "…", "id": "…", "tool": "notes",
 "summary": "Using notes · saving a note",
 "next": "A bot admin must approve. Poll get_request(id) for the result."}
```

- **Who decides** (unchanged): the bot admin and the GVS operator — inline on the card in
  their chat, or from the **Needs approval** group in their chat sidebar (visitor,
  signed-in user and MCP requests; opened read-only apart from Approve / Deny). The
  **Chat** tab badge counts pending approvals; nothing sits above the admin tabs. Visitors see the card as pending and cannot decide. Decision posts
  need the session and the CSRF token.
- **Over MCP**: `approvals.list`, `approvals.approve(id)` and `approvals.deny(id, reason?)`
  are listed and callable only by a token whose effective mode is *write without
  approval* — such a token can already run actions directly, so this grants nothing new.
  Any other token gets `{"status": "error"}` and the refusal is logged.
- **Outcome**: approve → `{"status": "executed", "result": …}` (or `failed`); deny →
  `{"status": "refused", "reason": …}`. The original caller polls `get_request(id)`
  (`pending` / `approved` / `denied`, plus `result` / `reason`). There is no REST endpoint for this.
- **In chat**: tools listed in the manifest key `approval_required` queue an approval
  instead of running. The card survives reloads and reopening the conversation; once
  decided it shows the result as an activity step, and the chat continues: the model
  gets the tool result (or the refusal) and writes one short follow-up message in that
  conversation (no tools offered; a model error just means no follow-up).
- **Log**: every decision (who, when, what, result) is under **Logs → Approval
  decisions**, plus `approval.requested` / `approval.decided` activity entries.

## Connect from Claude

1. Admin → tick **Advanced settings** → **MCP** → set **Access** (On) and **Save**.
2. **Add token**: name it, pick scope and expiry, **Create token**.
3. The one-time dialog shows the token and a ready Claude Desktop config (token filled in,
   URL built from the address you opened admin on, plus `/mcp`). **Copy** it.
4. Paste it into `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS;
   `%APPDATA%\Claude\claude_desktop_config.json` on Windows), then restart Claude Desktop.

```json
{
  "mcpServers": {
    "<bot-slug>": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "http://localhost:8080/mcp", "--header", "Authorization:${AUTH_HEADER}"],
      "env": { "AUTH_HEADER": "Bearer <token>" }
    }
  }
}
```

The token is in that dialog only; it is never stored (only its hash) or logged.

## Bots add MCP tools

Same extension points as [extending.md](extending.md). A bot tool appears over
MCP only when all of these are true:

1. `@tool("name", kind="read"|"action", expose=["chat", "mcp"])`
2. The name is in `tools_allowed`
3. The name is in `bot.yaml → mcp.expose` (default: `ask`, `search`, `list_items`)

The core fixture (`tests/fixtures/sample-bot/`) adds:

```yaml
mcp: { expose: [ask, search, list_items, email.send, notes, ping.echo] }
```

Product bots list their own tools the same way. A bot's `/r/<slug>/` routes require the bot-admin
session by default; `@user_level` pages follow the access policy and `@public` is only for
signature-verified per-integration webhooks; never a general API.
