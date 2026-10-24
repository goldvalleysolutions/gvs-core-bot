Custom tools for this box (0–3 `*.py` files), registered through `core.sdk`.

- `safety.py` — `safety.classify` (read). Rules-first EMERGENCY / URGENT /
  ROUTINE gate. No model.
- `tickets.py` — `tickets.create` (action), `tickets.list` and `tickets.get`
  (read). Role SQLite under `/data/front-desk/tickets.db`.

Built-ins on the allowlist: `clock.now`, `notes`, `email.send` (disabled
until SMTP_* are set on `/setup`; core allowlist + 10/hour). Web browsing
is not allowed and is refused + logged as `blocked`. SMS/voice adapters
live in `services/channels.py` as compile-only stubs (no Twilio).
