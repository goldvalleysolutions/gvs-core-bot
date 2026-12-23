# Glossary

Domain terms used in this codebase.

| Term | Meaning |
| --- | --- |
| Core | The `gvs-core-bot` Docker image (`goldvalleysolutions/core-bot`). The stable base that every product bot builds `FROM`. |
| Bot | A product built on Core. Each bot is a Docker image with a `bot/` pack (role.md, bot.yaml, skills/, tools/, theme). |
| Bot pack | The `/bot` folder in a product bot: role.md, bot.yaml, skills/, tools/, theme.yaml. Copied onto Core at build time. |
| Job | A bot's single purpose (e.g., "Hello Bot", "Inbox Assistant"). Each bot does one job. |
| Setup | First-boot wizard at `/setup`. Creates bot-admin login, picks LLM, enters keys. |
| Bot admin | The person who owns the bot instance. Created during setup. Can configure settings, approve actions. |
| GVS operator | Gold Valley internal login. Authenticates via signed Ed25519 token, not password. |
| MCP | Model Context Protocol. The only general external interface (`/mcp`). |
| Stub | The default LLM adapter for testing. No network calls, deterministic responses. |
| Approval card | Inline UI for approving gated actions. Tools in `approval_required` queue these. |
| `gvs_uid` | Per-browser unique ID stored in a cookie. Owns chat conversations. |
| Owner | Who owns a resource: `gvs_uid`, `user:<name>`, or `admin:<name>`. |
| Connector | External service integration (SMTP, IMAP). Configured in bot.yaml and /setup. |
| Extension point | SDK contract (`core/sdk/`) that lets bots add tools, services, jobs, connectors, wizard steps, admin panels. |
