Custom tools for this box (0–3 `*.py` files), registered through `core.sdk`.

Hello ships one role tool: `hours.today` (`hours.py`), plus the core built-ins
`clock.now`, `notes`, and `email.send` (disabled until SMTP_* are set on `/setup`).
Web browsing is not allowed and is refused + logged as `blocked`.
