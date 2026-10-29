# MCP and REST: one service layer

Every bot can be reached by an AI assistant over **MCP** at `/mcp` (Streamable HTTP)
as well as by the core REST API. MCP is part of the core. It does not replace REST.
Both adapters call the same functions in `core/services/`.

MCP is **off by default**. The bot admin turns it on, picks a mode, and issues a
named token (shown once, stored hashed). An MCP token cannot open admin, and an
admin session cannot call `/mcp`.

## What goes where

| Use | REST (`/api/...`, OpenAPI) | MCP (`/mcp`) |
|---|---|---|
| Web chat (the bot's own UI) | ✅ | — |
| Admin screens (bot admin; GVS operator) | ✅ | ❌ never |
| Setup (`/setup`) and credentials, API keys, SMTP | ✅ | ❌ never |
| Settings, theme, spend cap, MCP on/off, tokens | ✅ | ❌ never |
| Role, skills, memory, logs (GVS operator) | ✅ (operator only) | ❌ never |
| Webhooks in, integrations (n8n, Zapier) | ✅ | — |
| AI assistant **asks** the bot a question | ✅ `POST /api/ask` | ✅ `ask` |
| AI assistant **looks things up** (skills / FAQ / role data) | ✅ `GET /api/search` | ✅ `search` (+ bot tools) |
| AI assistant **lists items** (e.g. notes; bot collections) | ✅ `GET /api/items` | ✅ `list_items` |
| AI assistant **requests an action** (send, change data) | ✅ `POST /api/actions` | Depends on **MCP mode**: hidden in *read only* (default); waits on Approvals in *write with approval*; runs directly in *write without approval* |
| Check a requested action | ✅ `GET /api/approvals` | ✅ `get_request` (write modes only) |

**Rule:** MCP is a user-level door, like web chat. Admin, operator, keys and
settings have no MCP tool and no MCP route. Secrets never enter a prompt.

## Modes

| Mode | Action tools over MCP |
|---|---|
| **Read only** (default) | Not listed in `tools/list` and not callable. An `ask` cannot trigger them: the agent loop gets only read tools. |
| **Write with approval** | Listed. A call returns `pending_approval` and runs only after the bot admin approves it. |
| **Write without approval** | Listed and run directly, still behind `tools_allowed`, the email allowlist, 10 sends/hour, the $25 cap and the activity log. |

Tokens have no scope of their own. A mode change applies to every token at once.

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

Product bots list their own tools the same way. Extra REST routes mount at
`/r/<slug>/`.
