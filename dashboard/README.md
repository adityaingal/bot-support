# Operator dashboard

This directory is the functional browser dashboard served by the existing FastAPI app.
There is no Next.js build step and no separate deployment target.

## Files

- `index.html` — SPA shell: login gate, status overview, guild selector, settings panels, and clearly labelled Unavailable cards.
- `assets/styles.css` — responsive light/dark theme (system fonts, no CDN).
- `assets/app.js` — all API calls; no framework and no embedded secrets.

## How it is served

`bot/api/server.py` resolves this directory from `BOT_DIR` (`<repo>/bot`) as the repo-root
`dashboard/` folder and:

- mounts `assets/` at `/dashboard-assets` via `StaticFiles`;
- serves `GET /dashboard` from `dashboard/index.html` via `FileResponse`;
- falls back to the built-in inline status page if `dashboard/index.html` is absent
  (for example, a bot-only deployment with `rootDir: bot` that does not ship this folder).

Open `http://localhost:<API_PORT>/dashboard` after starting the bot/API.

## Authentication

The login form asks for `DASHBOARD_API_KEY` and sends it as
`Authorization: Bearer <key>` on protected requests. The key is kept only in
`sessionStorage` (default) or `localStorage` ("Remember on this device"); it is never
written into source, HTML, or logs by this dashboard. There is a "Clear saved key"
button and a sign-out button.

**This is a single-operator shared-key login, not Discord OAuth.** No OAuth client ID,
secret, callback, scopes, or per-user identity are implemented. Anyone with the key can
change every guild the bot can reach. Use a strong unique key and a trusted device.

## Endpoints used

Public (no key):

- `GET /api/status` — overview cards and raw API status (`?netcheck=1` on demand, cached 5 minutes).

Protected (Bearer API key, validated with `GET /api/v1/bot/info`):

- `GET /api/v1/bot/status` — gateway latency/shards;
- `GET /api/v1/guilds/` — guild selector;
- `GET`/`POST /api/v1/guilds/{id}/prefix`;
- `GET`/`PATCH /api/v1/guilds/{id}/automod`;
- `GET`/`PATCH /api/v1/guilds/{id}/tickets`;
- `GET`/`PATCH`/`DELETE /api/v1/guilds/{id}/welcome`;
- `GET`/`PATCH /api/v1/guilds/{id}/autoreact`;
- `GET`/`PATCH /api/v1/guilds/{id}/antinuke`;
- `GET`/`PATCH /api/v1/guilds/{id}/leveling`;
- `GET`/`PATCH /api/v1/guilds/{id}/verification`;
- `GET`/`PATCH /api/v1/guilds/{id}/logging`;
- `GET`/`PATCH /api/v1/admin/config` (changing `admin_ids` also requires a dev ID matching `OWNER_IDS`).

## Deliberately unavailable

Cards labelled **Unavailable** are informational only: there is no control behind them.
Music playback, moderation actions, backup/restore triggers, and Discord OAuth sign-in
have no safe backend endpoint (or no credentials) in this repository. Lavalink and backup
are shown as status only.
