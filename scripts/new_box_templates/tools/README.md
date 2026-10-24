Custom tools for this box (0–3 `*.py` files), registered through `core.sdk`.

This starter ships no role tools. The allowlist is the core built-in
`clock.now`. Add a `@tool("name")` module here and list the name in
`box.yaml → tools_allowed` when the role needs one. Web browsing is not
allowed and is refused + logged as `blocked`.
