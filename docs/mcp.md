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
| AI assistant **requests an action** (send, change data) | — | Depends on **MCP mode**: hidden in *read only* (default); waits on Approvals in *write with approval*; runs directly in *write without approval* |
| Check a requested action | Admin → Approvals | ✅ `get_request` (write modes only) |

**Rule:** MCP is a user-level door, like web chat. Admin, operator, keys and
settings have no MCP tool and no MCP route. Secrets never enter a prompt.

## Modes

| Mode | Action tools over MCP |
|---|---|
| **Read only** (default) | Not listed in `tools/list` and not callable. An `ask` cannot trigger them: the agent loop gets only read tools. |
| **Write with approval** | Listed. A call returns `pending_approval` and runs only after the bot admin approves it. |
| **Write without approval** | Listed and run directly, still behind `tools_allowed`, the email allowlist, 10 sends/hour, the $25 cap and the activity log. |

Each token has a **scope** (default *Same as bot access*) and an **expiry** (7, 30, 90,
365 days or never; adjustable later). A scope can only narrow the bot's access, never
widen it, so a mode change still applies to every token at once. Expired or revoked
tokens get 401.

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
session unless marked `@public` (signature-verified per-integration webhooks, visitor-safe
pages); never a general API.
