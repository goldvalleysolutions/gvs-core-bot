# UI style and frontend rules

Derived from `docs/gvs-ui-style-guide.md` and `core/ui/` on `test` branch. The definitive source is `docs/gvs-ui-style-guide.md`.

## Tokens

Tokens must match https://www.goldvalleysolutions.com exactly. Do not invent values.

| Token | Value |
| --- | --- |
| Brand gold | `#EDAA4B` = `rgb(237, 170, 75)` |
| Black | `#000000` |
| White | `#FFFFFF` |
| Nav background | `rgba(0, 0, 0, 0.90)` |
| Panel/dialog | `hsla(0, 0%, 100%, 0.20)` |
| Border radius (buttons, inputs) | `0.5rem` (8px) |
| Border radius (panels) | `1rem` (16px) |
| Font | Inter Variable (`/static/fonts/InterVariable.woff2`) |

## Visual rules

- **UI-001 (must)**: Gold is `#EDAA4B`, not a nearby yellow. No invented hex values.
  Example: `docs/gvs-ui-style-guide.md` Colors section

- **UI-002 (must)**: Header is a full-width `rgba(0,0,0,0.90)` sticky bar with backdrop blur. Never a floating pill (`border-radius: 999px` is forbidden).
  Example: `core/ui/html.py:chrome_nav()`

- **UI-003 (must)**: Footer is a full-width black bar at the bottom. Never a floating pill. Text: "Powered by Gold Valley Solutions".
  Example: `core/ui/html.py`

- **UI-004 (must)**: Buttons and inputs use `0.5rem` radius. Never `999px` pills.
  Example: `core/ui/gvs.css`

- **UI-005 (must)**: Panels/dialogs use `1rem` radius, 20% white background, `blur(12px)`, on the photo background.
  Example: `docs/gvs-ui-style-guide.md` Panels/dialogs section

- **UI-006 (must)**: No API in the top nav. MCP/API is an Admin tab, not a primary nav item.
  Example: AGENTS.md "MCP is the only external interface"

- **UI-007 (must)**: Bot pages use vendored Inter Variable font. No Google Fonts or CDNs.
  Example: `core/ui/fonts/InterVariable.woff2`

## Frontend code rules

- **FE-001 (must)**: No inline scripts in HTML. CSP is `script-src 'self'`.
  Example: `core/security.py:CSP`

- **FE-002 (must)**: Static assets served from `/static/`. Theme CSS at `/static/theme.css`, JS at `/static/bot.js`.
  Example: `core/app.py:css()`, `core/app.py:bot_js()`

- **FE-003 (must)**: Password fields have a show/hide toggle with proper `aria-label` and `aria-pressed`.
  Example: `docs/gvs-ui-style-guide.md` "Sign-in password"

- **FE-004 (must)**: Admin tabs use ARIA: `role="tablist"`, `role="tab"`, `role="tabpanel"`, `aria-selected`, keyboard navigation (ArrowLeft/Right, Home/End).
  Example: `docs/gvs-ui-style-guide.md` Tabs section

- **FE-005 (must)**: Form errors show inline under the field (`role="alert"`, `aria-invalid`), not only as a toast.
  Example: `docs/gvs-ui-style-guide.md`
