# GVS UI style guide (source of truth)

Every Gold Valley Bot page inherits chrome from `core/`. Visual tokens
must match **https://www.goldvalleysolutions.com** exactly. Do not invent
hex, radii, or type sizes.

**Captured:** 2026-10-29 against the live site (CloudFront, HTML last-modified
2026-10-14) and `/assets/css/tailwind.css` (Tailwind CSS v3.4.19 + daisyUI).

**GitHub:** `https://github.com/goldvalleysolutions/www.goldvalleysolutions.com`
returns 404 with this token. Org repo
`goldvalleysolutions/goldvalleysolutions` is README-only (no `frontend/`).
Values below are copied from live HTML class lists and the compiled CSS, not
guessed.

---

## Side by side: site vs bot @ 7fb9547 (before)

The current test branch is **not** the site. Floating pill header, pill
inputs/buttons (`border-radius: 999px`), heavy drop shadows, gradient-only
background, and a floating pill footer.

| Live site | Bot @ 7fb9547 |
|---|---|
| ![Site home](img/site-home.jpg) | ![Bot setup before](img/bot-setup-before.jpg) |

| Site header (full-width `bg-black/90`) | Site contact (photo + frosted form) |
|---|---|
| ![Site header](img/site-header.png) | ![Site contact](img/site-contact.jpg) |

| Site work cards (subtle, `rounded-xl`) | Site footer (full-width black bar) |
|---|---|
| ![Site work](img/site-work.jpg) | ![Site footer](img/site-footer.png) |

Overview of the live page (header → hero → services → work → thoughts →
contact glass form → footer):

![Site overview](img/site-overview.jpg)

## After this PR (bot chrome)

Hello Bot now uses the same sticky `bg-black/90` header, gold outline
CTA, contact-section photograph, `rounded-lg` controls, frosted `bg-white/20`
panels, and full-width black footer.

| Site contact (photo + frosted form) | Bot setup (after) |
|---|---|
| ![Site contact](img/site-contact.jpg) | ![Bot setup](img/bot-setup.jpg) |

| Bot sign-in (eye toggle) | Bot admin tabs |
|---|---|
| ![Bot login](img/bot-login.jpg) | ![Bot admin](img/bot-admin.jpg) |

| Bot admin → API (in-product table, no `/docs` iframe) | Bot chat |
|---|---|
| ![Bot admin API](img/bot-admin-api.jpg) | ![Bot chat](img/bot-chat.jpg) |

Mobile menu (full-bleed `bg-black/95` sheet, hamburger swaps to X):

![Bot mobile menu](img/bot-mobile-menu.jpg)

---

## Colors (hex / rgba from compiled CSS)

Brand gold is **one** value. Tailwind class `.bg-brand` / `.text-brand` /
`.border-brand` all compile to `rgb(237 170 75)`.

| Token | Value | CSS source |
|---|---|---|
| Brand / gold | `#EDAA4B` = `rgb(237, 170, 75)` | `.bg-brand{background-color:rgb(237 170 75/…)}`; `#formStatus.success{color:#edaa4b}` |
| Black | `#000000` | `.bg-black`, footer, header |
| White | `#FFFFFF` | `.text-white`, `.bg-white`, button hover |
| Nav background | `rgba(0, 0, 0, 0.90)` | `nav` class `bg-black/90` |
| Mobile menu bg | `rgba(0, 0, 0, 0.95)` | `#mobileMenu` `bg-black/95` |
| Nav divider | `hsla(0, 0%, 100%, 0.10)` | `border-white/10` |
| Panel / dialog | `hsla(0, 0%, 100%, 0.20)` | contact form `bg-white/20` |
| Input fill | `hsla(0, 0%, 100%, 0.10)` | `bg-white/10` |
| Input / panel border | `hsla(0, 0%, 100%, 0.20)` | `border-white/20` |
| Work-card fill | `hsla(0, 0%, 100%, 0.05)` | `bg-white/5` |
| Work-card border | `hsla(0, 0%, 100%, 0.10)` | `border-white/10` |
| Brand 10% wash | `rgba(237, 170, 75, 0.10)` | `bg-brand/10` (hero chip) |
| Brand 40% border | `rgba(237, 170, 75, 0.40)` | `border-brand/40` |
| Success flash | fill `rgba(237,170,75,.2)`, text `#edaa4b`, border `rgba(237,170,75,.3)` | `#formStatus.success` |
| Error flash | fill `rgba(220,53,69,.2)`, text `#f8a9b0` | `#formStatus.error` |
| Slate 200 (hero body) | `#E2E8F0` | `.text-slate-200` |
| Slate 300 (muted on dark) | `#CBD5E1` | `.text-slate-300` |
| Slate 400 (footer) | `#94A3B8` | `.text-slate-400` |
| Slate 600 (light-section body) | `#475569` | `.text-slate-600` |
| Slate 900 (light-section text) | `#0F172A` | `.text-slate-900` |
| Hero overlay | `linear-gradient(to right, rgba(0,0,0,.90), rgba(0,0,0,.80), rgba(0,0,0,.60))` | `from-black/90 via-black/80 to-black/60` |
| Contact overlay | `linear-gradient(to right, rgba(0,0,0,.95), rgba(0,0,0,.85), rgba(0,0,0,.60))` | `from-black/95 via-black/85 to-black/60` |

**Do not use** `#0B0C10` as a page fill in place of the photo. The live dark
chrome sits on a **photograph** plus the overlays above.

Bot pages are always the dark chrome (header + photo + frosted panels +
footer), never the site's white marketing sections.

---

## Fonts and weights

Live `<head>`:

```html
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet">
```

Compiled `html{font-family:Inter,sans-serif}`.

| Weight | Tailwind | Used for |
|---|---|---|
| 300 | `font-light` | Desktop nav links |
| 400 | (default) | Body, labels |
| 500 | `font-medium` | Labels (`text-sm font-medium`), hero chip |
| 600 | `font-semibold` | Brand wordmark, headings, primary buttons (daisyUI `.btn` is `font-weight:600`) |
| 700 | `font-bold` loaded | Not used on the homepage chrome |

**Bot implementation:** keep the vendored Inter Variable at
`/static/fonts/InterVariable.woff2` (OFL). Tests forbid Google Fonts / CDNs.
Map the same weights (300–700). Stack: `Inter, ui-sans-serif, system-ui, sans-serif`.

---

## Type scale (compiled Tailwind)

| Role | Classes on the site | Computed |
|---|---|---|
| Brand wordmark | `text-lg font-semibold tracking-tight` | `1.125rem` / `1.75rem` line-height, weight 600, `letter-spacing: -0.025em` |
| Nav links | `text-sm font-light` | `0.875rem` / `1.25rem`, weight 300 |
| Hero h1 | `text-4xl md:text-5xl font-semibold tracking-tight leading-tight` | `2.25rem` / `2.5rem`; md `3rem` / `1` |
| Section h2 | `text-3xl font-semibold tracking-tight` | `1.875rem` / `2.25rem` |
| Card / field h3 | `font-semibold text-lg tracking-tight` | `1.125rem` / `1.75rem` |
| Hero body | `text-lg leading-relaxed` | `1.125rem` / `1.75rem`, line-height `1.625` |
| Muted / helper | `text-sm` | `0.875rem` / `1.25rem` |
| Footer | `text-xs` | `0.75rem` / `1rem` |
| Chip | `text-xs font-medium` | `0.75rem`, weight 500 |
| Primary button | daisyUI `.btn` | `font-size: 0.875rem`, `font-weight: 600`, `line-height: 1em` |

Bot h1 on setup/admin/chat: use **`1.875rem` / weight 600 / tracking-tight**
(section h2), not a marketing hero.

---

## Spacing

From compiled utilities actually used on header, contact form, and footer:

| Token | Value | Where |
|---|---|---|
| Page gutter | `px-6` = `1.5rem` | Header inner, footer inner, contact |
| Header vertical | `py-3` = `0.75rem` | Header bar |
| Header inner max | `max-w-6xl` = `72rem` | Header, footer, sections |
| Nav link gap | `gap-8` = `2rem` | Desktop menu |
| Brand gap | `gap-2` = `0.5rem` | Logo + wordmark |
| Form padding | `p-8` = `2rem` | Contact dialog |
| Form stack | `space-y-4` = `1rem` | Fields |
| Label → control | `mb-1.5` = `0.375rem` | Labels |
| Footer vertical | `py-3` = `0.75rem` | Footer bar |
| Card padding | `p-6` = `1.5rem` | Work cards |
| CTA padding (nav) | `px-5 py-1.5` | Let's Talk |
| CTA padding (form) | daisyUI `.btn` + `px-6` | height `3rem`, horizontal `1.5rem` |

---

## Border radius (not bubbly)

| Token | Value | Where |
|---|---|---|
| `rounded-lg` | **`0.5rem` (8px)** | Buttons, inputs, selects, textareas, Let's Talk, form-status |
| `rounded-xl` | **`0.75rem` (12px)** | Work cards, thought cards |
| `rounded-2xl` | **`1rem` (16px)** | Contact form / dialogs / bot panels |
| `rounded-full` | `9999px` | Hero chip **only** |
| daisyUI `--rounded-btn` | `0.5rem` | `.btn`, `.input`, `.select`, `.textarea` |
| daisyUI `--rounded-box` | `1rem` | `.card` |
| daisyUI `--tab-radius` | `0.5rem` | Tabs |

**Forbidden on the bot:** `border-radius: 999px` / pill inputs / pill
buttons / pill footer. Those are what made 7fb9547 look unlike the site.

---

## Shadows and blur

The site is mostly **flat**. Heavy `box-shadow` is not the look.

| Token | Value | Where |
|---|---|---|
| Header / footer | none | sticky bar, black footer |
| Contact form | none (frosted fill only) | `bg-white/20 backdrop-blur-md` |
| daisyUI `.btn` | `0 1px 2px 0 rgba(0,0,0,.05)` | default; outline buttons set shadow to none |
| Work-card hover | `0 5px 20px rgba(237, 170, 75, 0.25)` | `hover:shadow-[0_5px_20px_rgba(237,170,75,0.25)]` |
| `backdrop-blur-md` | `blur(12px)` | Header, contact form |
| `backdrop-blur-sm` | `blur(4px)` | Work cards |

**Forbidden:** `0 16px 40px` / `0 24px 50px` glass blobs from 7fb9547.

---

## Background image + semi-transparent dialogs

Hero (live HTML):

```html
style="background-image:url('https://images.unsplash.com/photo-1517245386807-bb43f82c33c4')"
class="bg-fixed bg-cover bg-center"
```

Contact (the dialog pattern the bot must copy):

```html
style="background-image:url('https://images.unsplash.com/photo-1542744173-8e7e53415bb0')"
class="bg-fixed bg-cover bg-center relative"
```

License: Unsplash (free to use). Mike's site already uses both. Vendor the
**contact** photo into `core/ui/brand/` and serve it at
`/static/brand/gvs-bg.jpg` so the bot stays offline (no Unsplash, no CDN).

Bot `html`/`body`:

1. `background-image` = vendored contact photo, `background-size: cover`,
   `background-position: center`, `background-attachment: fixed`.
2. Dark overlay matching contact:
   `linear-gradient(to right, rgba(0,0,0,.95), rgba(0,0,0,.85), rgba(0,0,0,.60))`.
3. Panels / cards / setup dialogs sit on that photo using the contact-form
   recipe: `background: hsla(0,0%,100%,0.20); backdrop-filter: blur(12px);
   border-radius: 1rem; padding: 2rem;`. No extra drop shadow.

---

## Header and nav (copy this markup/style)

Live header (homepage and `/about.html` are identical):

```html
<nav class="sticky top-0 z-50 bg-black/90 backdrop-blur-md">
  <div class="max-w-6xl mx-auto px-6 py-3 flex items-center justify-between">
    <a href="/" class="flex items-center gap-2 text-white font-semibold text-lg tracking-tight">
      <img src="/assets/images/logo.png" alt="Gold Valley Solutions" class="h-8 w-auto" />
      Gold Valley Solutions
    </a>
    <div class="hidden md:flex items-center gap-8 text-sm font-light text-white">
      <a href="/" class="hover:text-brand transition">Home</a>
      <!-- … Services, Work, Thoughts, About … -->
      <a href="/#contact" class="border-2 border-brand rounded-lg px-5 py-1.5 hover:bg-brand transition">Let's Talk</a>
    </div>
    <button id="navToggle" … aria-label="Open menu" aria-expanded="false" aria-controls="mobileMenu">…</button>
  </div>
  <div id="mobileMenu" class="hidden md:hidden border-t border-white/10 bg-black/95 backdrop-blur-md">
    <div class="max-w-6xl mx-auto px-6 py-4 flex flex-col gap-4 text-sm text-white">…</div>
  </div>
</nav>
```

Mapped CSS:

| Rule | Value |
|---|---|
| Position | `sticky; top: 0; z-index: 50` |
| Bar | full viewport width, `background: rgba(0,0,0,0.90)`, `backdrop-filter: blur(12px)` |
| Inner | `max-width: 72rem; margin-inline: auto; padding: 0.75rem 1.5rem; display: flex; align-items: center; justify-content: space-between` |
| Logo | height `2rem` (`h-8`), width auto |
| Wordmark | white, `1.125rem`, weight 600, `letter-spacing: -0.025em` |
| Links | white, `0.875rem`, weight 300, gap `2rem`; hover `#EDAA4B` |
| Primary CTA | `border: 2px solid #EDAA4B; border-radius: 0.5rem; padding: 0.375rem 1.25rem`; hover fill `#EDAA4B` |
| Breakpoint | desktop nav `hidden` below `768px`; hamburger + `#mobileMenu` |

**Bot header:** same bar. Brand lockup is the GVS mark + the **bot name**
(e.g. `Hello Bot`) in the wordmark style. Desktop links: `Chat`, then
GVS-only items when applicable. **Admin** is the gold-outline CTA (site's
Let's Talk). **API is not a top-nav item.**

Mobile: hamburger (`aria-label` / `aria-expanded` / `aria-controls`) as in
`/assets/js/nav.js`. Collapse below `768px`.

**Forbidden:** floating / centered / rounded-pill header (`border-radius:
1.25rem`, `width: min(64rem, calc(100% - 1.5rem))`, `top: 0.75rem`).

---

## Footer (copy this)

```html
<footer class="bg-black py-3">
  <div class="max-w-6xl mx-auto px-6 flex items-center justify-center gap-2">
    <img src="/assets/images/logo.png" alt="Gold Valley Solutions" class="h-8 w-auto" />
    <p class="text-slate-400 text-xs">&copy; 2026 Gold Valley Solutions</p>
  </div>
</footer>
```

| Rule | Value |
|---|---|
| Position | in document flow at the bottom of the column (not a floating pill) |
| Bar | full width, `background: #000`, `padding-block: 0.75rem` |
| Inner | `max-width: 72rem; margin-inline: auto; padding-inline: 1.5rem; display: flex; align-items: center; justify-content: center; gap: 0.5rem` |
| Logo | height `2rem` |
| Text | `#94A3B8`, `0.75rem` |

Bot copy stays **Powered by Gold Valley Solutions** (product requirement /
existing tests) and links to `https://www.goldvalleysolutions.com`. Visual
chrome must still be this full-width black bar.

**Forbidden:** `position: fixed` pill footer with `border-radius: 999px`.

---

## Buttons (gold)

Two sizes, both gold, both **`border-radius: 0.5rem`**, never pills.

**Nav / secondary outline** (Let's Talk):

```
border: 2px solid #EDAA4B;
border-radius: 0.5rem;
padding: 0.375rem 1.25rem;
color: #fff;
background: transparent;
```
Hover: `background: #EDAA4B`.

**Primary form button** (Send Message / Save / Log in / Send):

daisyUI `.btn` + `bg-brand hover:bg-white hover:text-brand border-2 border-brand text-white rounded-lg`:

| Rule | Value |
|---|---|
| Height | `3rem` (min-height `3rem`) |
| Padding inline | `1.5rem` (`px-6`) on top of daisyUI `1rem` |
| Font | `0.875rem`, weight **600** |
| Fill | `#EDAA4B` |
| Border | `2px solid #EDAA4B` |
| Radius | `0.5rem` |
| Hover | `background: #fff; color: #EDAA4B` (site `hover:text-brand`) |
| Full width | on auth / setup cards (`w-full`) |

Focus: `outline: 2px solid; outline-offset: 2px` (daisyUI `.btn:focus-visible`).
Use brand gold for the outline on the bot.

---

## Inputs, selects, textareas

Contact form controls:

```
class="input w-full bg-white/10 border-white/20 text-white placeholder:text-white/70 rounded-lg"
```

daisyUI `.input`:

| Rule | Value |
|---|---|
| Height | `3rem` |
| Padding | `0 1rem` |
| Font | inherit, `1rem` |
| Radius | `0.5rem` (`rounded-lg` / `--rounded-btn`) |
| Fill | `hsla(0,0%,100%,0.10)` |
| Border | `1px solid hsla(0,0%,100%,0.20)` |
| Color | `#fff` |
| Placeholder | `hsla(0,0%,100%,0.70)` |
| Label | `block text-sm font-medium text-white mb-1.5` |

Textarea: same colors/radius; daisyUI `.textarea` padding `0.5rem 1rem`.
Select: same; custom chevron from daisyUI `.select`.

**Forbidden:** `border-radius: 999px` on inputs.

---

## Tabs (site has no tab widget — connected strip, gold underline)

daisyUI tokens on the compiled sheet: `--tab-border: 1px; --tab-radius: 0.5rem`.
The homepage does not render `.tabs`. Bot admin tabs must still *look* like
GVS: square-ish gold, not pills.

**Updated 2026-10-30 (Mike):** admin tabs are one **connected tab strip**, not a
row of bordered buttons.

| State | Style |
|---|---|
| Tablist | `display: flex; gap: 0; border-bottom: 1px solid rgba(255,255,255,0.20); overflow-x: auto` (scrolls on mobile, never wraps into button rows) |
| Tab | no border box; `border-bottom: 2px solid transparent; border-radius: 0.5rem 0.5rem 0 0; padding: 0.625rem 1rem; color: #CBD5E1; background: transparent; font-size: 0.875rem; font-weight: 300; white-space: nowrap` |
| Tab hover | `color: #EDAA4B; background: rgba(255,255,255,0.05)` |
| Tab selected | `color: #fff; font-weight: 600; background: rgba(255,255,255,0.05); border-bottom-color: #EDAA4B` (gold underline) |

Behavior (required): `role="tablist"` / `role="tab"` / `role="tabpanel"`,
`aria-selected`, `aria-controls`, `tabindex` (roving), **ArrowLeft /
ArrowRight / Home / End**.

Admin is **one page of tabs**, not a row of page-to-page header buttons.
Tabs: Model, Email, Look, This bot, Logs, **Users**, MCP, Data. Nothing sits above the tab bar.

**Approvals live in the chat UI.** A small gold count badge (`.chat-badge`, 10px radius,
hidden at 0) sits next to the **Chat** tab for admins. Pending cards stay in their own
conversation; the history sidebar marks such conversations with a count (`.pending-mark`).
Other people's requests (visitors, signed-in users, MCP) are listed in a **Needs approval**
group above *History*; opening one shows the conversation read-only (no composer, a muted
“Read-only” note) with Approve / Deny on the cards.

**Sign-in pages.** `/login` (users) and `/admin/login` (admin) use the same glass card,
labels and show/hide password button. The access choice (setup step and Users tab) is two
bordered radio rows (`label.choice`); the selected one wears the gold border.

---

## Panels / dialogs

Copy the contact form:

| Rule | Value |
|---|---|
| Background | `hsla(0, 0%, 100%, 0.20)` |
| Blur | `backdrop-filter: blur(12px)` |
| Radius | `1rem` (`rounded-2xl`) |
| Padding | `2rem` |
| Max width (auth) | `28rem` (`max-w-md`) |
| Text | white |

Work-card variant (secondary blocks, logs): `background: hsla(0,0%,100%,0.05);
border: 1px solid hsla(0,0%,100%,0.10); border-radius: 0.75rem;
backdrop-filter: blur(4px)`.

---

## Bot-specific layout rules (behavior, not look)

These are product rules that sit on top of the site chrome. They do not
change the tokens above.

1. **No API page.** MCP is the only external interface: there is no Admin → API
   tab, no `/reference`, `/docs`, `/redoc` or `/openapi.json`, and nothing links to
   them. Top nav is **Chat** and **Admin** only, as tabs: only the current view wears
   the gold outline (`aria-current=page`). Admin shows **Model**, (Email), the bot's
   own tab (named from `bot.yaml`, else *Core Bot*), **Users**; **Logs** and
   **MCP** appear only with **Advanced settings** ticked (saved per bot). Dialogs
   (MCP Add token, Adjust expiration, one-time token reveal) use the frosted
   `bg-white/20` panel over a black/60 backdrop.
2. **Sign-in password:** standard show/hide. Eye icon **button** next to the
   password field, `aria-label` (`Show password` / `Hide password`),
   `aria-pressed`, keyboard accessible (native button, focus-visible).
3. Keep PR 12/13 behavior: setup values persist into Admin, per-browser
   `gvs_uid` chat history, login-fail toast (`role="alert"`). Stub LLM only.
4. Footer text remains `Powered by Gold Valley Solutions` and cannot be
   hidden by theme YAML.

---

## Checklist for later CSS changes

Before landing a chrome change, confirm against this file:

- [ ] Gold is `#EDAA4B`, not a nearby yellow
- [ ] Header is a full-width `rgba(0,0,0,0.90)` bar, not a floating pill
- [ ] Footer is a full-width black bar, not a floating pill
- [ ] Buttons and inputs are `0.5rem` radius, not `999px`
- [ ] Panels are `1rem` radius, 20% white, `blur(12px)`, on the photo
- [ ] No API in the top nav; API is an Admin tab; no summary cards
- [ ] Screenshots in `docs/img/` updated when chrome changes

### Lists of accounts on narrow screens

Admin lists such as Users render as stacked rows (`ul.user-list > li.user-row`), never a
wide table: on phones each row becomes a card with full-width controls, and nothing scrolls
sideways. Form errors show inline under the field (`small.field-error`, `role=alert`,
`aria-invalid` on the input), not only as a toast.
