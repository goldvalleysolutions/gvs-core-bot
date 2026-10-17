# Extending the core: how a [Role] in a Box is built

The core is a **stable base image**, `<ns>/gvs-box-base:<X.Y.Z>` (also tagged `X.Y`).
A role image builds `FROM` a pinned core `X.Y` and adds files under `/box`. It never
patches core code; needing more is a core change with a new core version, never a fork.

```dockerfile
ARG BASE_IMAGE=<ns>/gvs-box-base
ARG CORE=0.1                    # pin X.Y (picks up patches); never latest
FROM ${BASE_IMAGE}:${CORE} AS base
FROM base
COPY boxes/<slug>/ /box/
```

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

The plugin loader (`core/plugins/`, PR 2) reads `/box/box.yaml` at startup and registers
everything above. Contracts in `core/sdk/` change only with a minor (new point) or major
(breaking) core version bump.

## First-boot setup is core, not an extension
Every box starts at `/setup` until `/data` holds a configuration: root password, LLM
provider + model, the LLM key, and the tool credentials the box's `connectors` declare,
then any box steps under `wizard`, then a self-test. Keys are stored only in
`/data/secrets.enc`, encrypted at rest with a per-box key (`/data/keys/master.key`, 0600).
A role can add steps but cannot skip or replace the core flow.
