# Extending the core: how a [Role] in a Box is built

The core is a **stable base image**, `<ns>/gvs-box-base:<X.Y.Z>` (also tagged `X.Y`).
A role image builds `FROM` a pinned core `X.Y` and adds files under `/box`. It never
patches core code; needing more is a core change with a new core version, never a fork.

## Day one: `new-box <slug>`

From this checkout, create a ready `boxes/<slug>/` tree (minimal valid role, not a
Hello clone). No hand edits should be required before `make test`, `make build`,
and `docker run` → `/setup`.

```bash
make new-box SLUG=demo          # or: python scripts/new_box.py demo
make lint-box BOX=demo
make test
make build BOX=demo
docker run -d -p 8080:8080 -v demo-data:/data demo-in-a-box
# open http://localhost:8080 → /setup, stub model, self-test green
```

`make scaffold-smoke` generates a throwaway `scaffold-smoke` slug and proves that
path (CI does the same on amd64 and arm64). Do not overwrite `boxes/hello/`,
`boxes/inbox-assistant/`, `boxes/manuals-expert/`, or `boxes/front-desk/`
(product boxes from this scaffold).

```dockerfile
ARG CORE=0.1                    # pin X.Y (picks up patches); never latest
ARG BASE_IMAGE=gvs-box-base:${CORE}
FROM ${BASE_IMAGE}
COPY boxes/<slug>/ /box/
```

Local `make build` tags `gvs-box-base:<X.Y>` first so that default FROM resolves. Bake
overrides `BASE_IMAGE` to the bare name `gvs-box-base` and feeds
`contexts = { "gvs-box-base" = "target:base" }` so a dry run never pulls from Hub. Do
not use `FROM ${BASE_IMAGE}:${CORE} AS base` / `FROM base`: that makes `base` a stage
and shadows the named context.

`box.yaml` pins the same version: `core: "0.1"`. The core refuses to start (and
`/health` returns 503) if it doesn't satisfy the pin: 0.x needs the same minor, from
1.0 on, the same major and a minor at or above the pin.

Names: core repo and image `gvs-box-base`; role image `<ns>/<slug>-in-a-box`
(product "[Role] in a Box"); box folder `boxes/<slug>/`. Example: slug `hello` →
`boxes/hello/` → `<ns>/hello-in-a-box` ("Hello in a Box").

## Extension points (`core/sdk/`)

| A role adds | Where | Contract | PR 1 status |
|---|---|---|---|
| Role, skills, theme, demo | `/box/role.md`, `skills/*/SKILL.md`, `theme.yaml`, `demo/` | `box.yaml` validated against `schema/box.schema.json` | schema + `make lint-box` |
| Tools | `/box/tools/*.py` (0-3) or a package in the `gvs_box_base.tools` entry-point group | `@tool("name")` from `core.sdk`; offered only if listed in `tools_allowed`, others refused + logged `blocked` | decorator + registry |
| Services (routes, jobs) | `/box/services/*.py`, `services: services/` | module exposes `router` (FastAPI, mounted under `/r/<slug>/`) and/or `jobs` | contract only |
| Connectors | `/box/connectors/*.py`, listed under `connectors` | subclass `core.sdk.connector.Connector` (stub + live); secret **names** in `box.yaml` | contract only |
| Setup steps | `/box/wizard/*.yaml`, listed under `wizard` | extra steps appended to the core first-boot `/setup` flow | contract only |
| Admin panels | `/box/admin/*.yaml`, listed under `admin_panels` | fields + `level: box_admin` or `root` | contract only |
| MCP tools | `@tool(..., expose=["mcp"])` + optional `mcp.expose` in `box.yaml` | Core offers `ask`, `search`, `list_items` (and `get_request` in write modes). A role tool is listed only if it is allowed, exposed, and named in `mcp.expose`. See [mcp.md](mcp.md). | core adapter |

The plugin loader (`core/plugins/`, PR 2) reads `/box/box.yaml` at startup and registers
everything above. Contracts in `core/sdk/` change only with a minor (new point) or major
(breaking) core version bump.

## First-boot setup is core, not an extension
Every box starts at `/setup` until `/data` holds a configuration. The **box admin**
creates the box-admin login, picks the LLM provider + model, enters the LLM key, and
enters the tool credentials the box's `connectors` declare, then any box steps under
`wizard`, then a self-test. Keys are stored encrypted in the one SQLite DB under `/data`.
A role can add steps but cannot skip or replace the core flow. The GVS operator
login (`cli/gvs-root`, default private key `~/.ssh/gvs_root` on Mike's machines)
is GVS-only and is not part of `/setup`.

## MCP (Hello test step 9 uses this later)
MCP ships in the core at `/mcp`. A role does not edit `core/`. To offer extra
tools to an assistant, set `expose=["mcp"]` on the tool and list the name in
`box.yaml`:

```yaml
mcp: { expose: [ask, search, list_items, email.send] }
```

Default expose is `ask`, `search`, `list_items`. Bad names fail the schema
check. Hello's try-it notes for step 9 land with the Hello role (PR 3b).

## Storage
Everything the core saves lives in **one** SQLite file, `/data/box.db`: settings,
encrypted secrets, role and skill edits, memory (short-term, long-term summaries, user
facts), chat history and logs. On first boot the image's `role.md` and
`skills/*/SKILL.md` are seeded into that DB so later edits apply without a rebuild.
