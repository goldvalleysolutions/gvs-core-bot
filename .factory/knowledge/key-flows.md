# Key flows

Flows where a defect costs the most. Test planning and the coverage audit treat these as key.

## First-boot setup (`/setup`)

The first thing any user sees. With no configuration in `/data`, every route except `/health` redirects here.

Steps:
1. Create bot-admin login (username, password, email)
2. Pick LLM provider and model, enter its key
3. Enter connector credentials (SMTP, etc.) if the bot declares them
4. Wizard steps from the bot's `bot.yaml`
5. Self-test

**Key invariants:**
- `/health` works before and after setup
- Keys are write-only and masked in the UI
- Setup cannot be bypassed

## Chat flow (`/`)

The core user experience: sending a message and receiving a response.

Steps:
1. User sends message via POST `/`
2. Rate limiting checked
3. Conversation created or continued
4. LLM adapter called with context
5. Tool calls executed if needed (with approval gating)
6. Response streamed or returned as JSON/HTML

**Key invariants:**
- Conversations are owned by the sender (`gvs_uid` or signed-in user)
- Tools in `approval_required` queue an inline card
- Errors show but don't save as model replies

## Admin authentication

Two paths: bot admin (`/admin/login`) and GVS operator (signed token).

**Key invariants:**
- Failed logins trigger rate limiting and lockout
- GVS operator uses Ed25519 token (15-minute max, one-time nonce)
- Session cookies are HttpOnly, SameSite=Lax, Secure on HTTPS

## MCP access (`/mcp`)

The only general external interface.

**Key invariants:**
- Token-authenticated or session-authenticated
- No REST endpoints exposed
- Approval-gated tools require admin decision
