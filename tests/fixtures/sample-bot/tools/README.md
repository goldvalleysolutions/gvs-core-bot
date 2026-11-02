Custom tools for this fixture bot (0–3 `*.py` files), registered through `core.sdk`.

Sample ships `hours.today` (`hours.py`) and `ping.echo` (`ping.py`), plus the
core built-ins `clock.now`, `notes`, and `email.send` (disabled until SMTP_*
are set on `/setup`). Web browsing is not allowed and is refused + logged as
`blocked`.
