# Architecture

C4 diagrams for gvs-core-bot in Mermaid format.

## Context (Level 1)

```mermaid
C4Context
    title System Context: Gold Valley Bots Core

    Person(user, "Bot User", "Uses the bot through web UI or MCP")
    Person(admin, "Bot Admin", "Configures and monitors the bot")
    Person(gvs, "GVS Operator", "Gold Valley internal support")

    System(core, "Core Bot", "FastAPI app serving chat, admin, MCP")

    System_Ext(llm, "LLM Provider", "OpenAI, Anthropic, OpenRouter, etc.")
    System_Ext(smtp, "SMTP Server", "Outbound email")
    System_Ext(imap, "IMAP Server", "Inbound email (read-only)")

    Rel(user, core, "Chats via", "HTTP/SSE")
    Rel(admin, core, "Configures via", "/admin, /setup")
    Rel(gvs, core, "Accesses via", "Signed token")
    Rel(core, llm, "Sends prompts", "HTTPS")
    Rel(core, smtp, "Sends email", "SMTP/TLS")
    Rel(core, imap, "Reads email", "IMAP/TLS")
```

## Container (Level 2)

```mermaid
C4Container
    title Container: Core Bot

    Container(app, "FastAPI App", "Python 3.12", "Handles all HTTP: chat, admin, setup, MCP, static")
    ContainerDb(db, "SQLite DB", "/data/bot.db", "Settings, secrets, conversations, logs")
    Container(key, "Master Key", "/data/bot.key", "Encrypts secrets at rest")

    Rel(app, db, "Reads/writes", "sqlite3")
    Rel(app, key, "Uses for", "encryption")
```

## Component (Level 3)

```mermaid
C4Component
    title Components: core/ modules

    Component(config, "core/config", "Settings, VERSION, bot.yaml loader")
    Component(app, "core/app", "FastAPI app factory, routes")
    Component(llm, "core/llm", "LLM adapters: stub, openai_compat, anthropic")
    Component(loop, "core/loop", "Agent loop: prompt → response → tool calls")
    Component(tools, "core/tools", "Built-in tools: email, imap")
    Component(store, "core/store", "SQLite + crypto")
    Component(auth, "core/auth", "Users, sessions, CSRF, rate limits, GVS tokens")
    Component(admin, "core/admin", "Admin panel routes")
    Component(setup, "core/setup", "First-boot wizard")
    Component(mcp, "core/mcp", "MCP server mount")
    Component(sdk, "core/sdk", "Extension points for bots")
    Component(ui, "core/ui", "HTML rendering, theme, chat UI")
    Component(jobs, "core/jobs", "In-process job scheduler")
    Component(memory, "core/memory", "Conversation context, facts, lessons")
    Component(services, "core/services", "Chat service, approval actions")
    Component(pdf, "core/pdf", "PDF text extraction")
    Component(plugins, "core/plugins", "Bot pack loader")

    Rel(app, config, "Reads settings")
    Rel(app, store, "All persistence")
    Rel(app, auth, "Authentication")
    Rel(app, llm, "LLM calls")
    Rel(loop, llm, "chat()")
    Rel(loop, tools, "execute()")
    Rel(app, mcp, "MCP mount")
    Rel(plugins, sdk, "Registers extensions")
```

## Data flow: Chat request

```mermaid
sequenceDiagram
    participant U as User
    participant A as FastAPI
    participant L as Loop
    participant LLM as LLM Adapter
    participant T as Tools
    participant S as Store

    U->>A: POST / {text}
    A->>S: get/create conversation
    A->>L: ask(store, text, turn)
    L->>S: load context
    L->>LLM: chat(messages, tools, model)
    LLM-->>L: Reply (text, tool_calls)
    alt tool_calls present
        L->>T: execute(tool, args)
        T-->>L: result
        L->>LLM: chat(messages + result)
        LLM-->>L: Reply (text)
    end
    L->>S: save message
    L-->>A: result
    A-->>U: JSON/HTML/SSE
```
