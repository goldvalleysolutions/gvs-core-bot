# Security notes

How core protects a bot, and the limits of each protection.

## Passwords

- New passwords need **at least 12 characters**: the bot admin password at setup, and
  user passwords in Admin → Users (add and reset). A shorter one is refused with an
  inline error next to the field (`Use at least 12 characters for the password.`).
- Existing hashes keep working: the rule applies only when a password is set.
- Hashing is PBKDF2-SHA256 with 600,000 rounds (`pbkdf2_sha256$<rounds>$<salt>$<dk>`).
  Older hashes (200,000 rounds) are re-hashed transparently at the next successful sign-in
  (logged as `auth.rehash`).

## Login lockout and chat rate limit (in memory, per process)

- **Login lockout:** 5 failed sign-ins for one account from one IP lock that pair for
  15 minutes. It applies to the admin login (`/admin/login`) and user login (`/login`)
  and is logged as `login.failed` and `login.locked`.
- **Chat rate limit:** `chat_rate_per_min` (default 20) messages per minute per visitor
  (`gvs_uid`) or signed-in user, and 3x that per IP. `0` turns it off; admins are exempt.
  Blocked requests get HTTP 429, `Retry-After: 60` and a friendly message, and are logged as
  `chat.rate_limited`.
- **Both counters live in the server process's memory.** They are **not** stored in the
  database, so:
  - a restart (deploy, crash, container recreate) clears all lockouts and counters;
  - if you run several workers or replicas, each counts on its own, so the effective limit
    is multiplied by the number of processes.
  The bot image runs one process per bot, which is the supported setup. Put a rate limit at
  your reverse proxy too if you need limits that survive restarts or span replicas.

## HTTPS, cookies and headers

- Cookies get `Secure` and responses get HSTS when the request is HTTPS: the request scheme
  (uvicorn `--proxy-headers`), or `X-Forwarded-Proto: https` from a peer listed in
  `GVS_TRUSTED_PROXIES` (comma-separated IPs, default `127.0.0.1,::1`). The client IP used
  by the limits also comes from `X-Forwarded-For` only for those trusted peers.
- The session cookie `gvs_sid` lasts 24 hours (`Max-Age=86400`).
- Every response sends CSP (`'self'`, no inline script), `X-Frame-Options: DENY` /
  `frame-ancestors 'none'`, `Referrer-Policy: strict-origin-when-cross-origin` and
  `X-Content-Type-Options: nosniff`.
