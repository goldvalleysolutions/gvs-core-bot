Custom tools for this bot (0–3 `*.py` files), registered through `core.sdk`.

This starter ships no extra tools. The allowlist is the core built-in
`clock.now`. Add a `@tool("name")` module here and list the name in
`bot.yaml → tools_allowed` when the job needs one. Web browsing is not
allowed and is refused + logged as `blocked`.
