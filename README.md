<div align="center">

```
███████╗██╗   ██╗██████╗  ██████╗ ██╗  ██╗
╚══███╔╝╚██╗ ██╔╝██╔══██╗██╔═══██╗╚██╗██╔╝
  ███╔╝  ╚████╔╝ ██████╔╝██║   ██║ ╚███╔╝ 
 ███╔╝    ╚██╔╝  ██╔══██╗██║   ██║ ██╔██╗ 
███████╗   ██║   ██║  ██║╚██████╔╝██╔╝ ██╗
╚══════╝   ╚═╝   ╚═╝  ╚═╝ ╚═════╝ ╚═╝  ╚═╝
```

<h3>Support Web — a feature-rich Discord bot with a FastAPI-served operator dashboard</h3>

<a href="https://nexiohost.in"><img src="https://img.shields.io/badge/⭐%20PREMIUM%20HOSTING-NexioHost-FFD700?style=for-the-badge&labelColor=1a1a2e&color=FFD700&logoColor=FFD700"/></a>

<p>
  <a href="https://python.org"><img src="https://img.shields.io/badge/Python-3.11--3.13-3776AB?style=for-the-badge&logo=python&logoColor=white"/></a>
  <a href="https://fastapi.tiangolo.com"><img src="https://img.shields.io/badge/FastAPI-Backend-009688?style=for-the-badge&logo=fastapi&logoColor=white"/></a>
  <a href="https://discordpy.readthedocs.io"><img src="https://img.shields.io/badge/Discord.py-v2-5865F2?style=for-the-badge&logo=discord&logoColor=white"/></a>
</p>
<p>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-red?style=for-the-badge"/></a>
  <a href="https://discord.gg/UVRWygSpJq"><img src="https://img.shields.io/badge/Discord-Join_Server-5865F2?style=for-the-badge&logo=discord&logoColor=white"/></a>
</p>
<p>
  <a href="https://render.com/deploy?repo=https://github.com/adityaingal/support-web" target="_blank"><img src="https://render.com/images/deploy-to-render-button.svg" alt="Deploy to Render"/></a>
</p>

</div>

---

## ✦ Overview

Support Web is a feature-rich Discord bot with an operator dashboard for managing guild configuration. Built on `discord.py v2` and `FastAPI`; the dashboard is a same-origin static SPA served by the API.

```
support-web/
├── 🤖  bot/                   Python Discord bot + FastAPI backend
│   ├── api/                   Dashboard REST API (FastAPI)
│   ├── cogs/                  All bot features (commands, events, antinuke, automod…)
│   ├── core/                  Bot client, context, cog base
│   ├── utils/                 Shared utilities (emoji, tools, sync, cloudflare tunnel…)
│   ├── assets/                Fonts, backgrounds, GIFs
│   └── CodeX.py               Entry point
│
├── 🌐  dashboard/             Static operator SPA served by FastAPI
│   ├── index.html             Shell and login card
│   └── assets/                styles.css, app.js
│
└── support-web/bot/           Stale duplicate — do not patch or deploy
```

> **Working operator dashboard:** the FastAPI app now serves the browser SPA in
> [`dashboard/`](dashboard/README.md) at `GET /dashboard`, with assets at
> `/dashboard-assets`. It uses an operator API-key login (single operator, **not**
> Discord OAuth) and calls the real `/api/v1` routes. Older Next.js/OAuth notes
> further down are historical and describe a frontend that is **not** present
> in this repository. Current docs: `REPAIR_REPORT.md`, `ARCHITECTURE.md`,
> `DEPLOYMENT.md`, `CONFIGURATION.md`, `DATABASE.md`, `SECURITY.md`, `TESTING.md`, `API.md`.

---

## ✦ Creator

| | |
|---|---|
| **Project** | **Support** — Discord Support Bot + Web Dashboard |
| **Creator** | **OGADI** |
| **Discord Server** | https://discord.gg/UVRWygSpJq |
| **License** | MIT |

---

## ✦ Features

<table>
<tr>
<td width="50%">

**🛡️ Security**
- Antinuke — ban, kick, channel & role flood, webhook abuse, bot adds, prune
- Automod — spam, caps, links, invites, mass mentions, emoji spam
- Anti-member update protection
- Whitelist / unwhitelist system
- Emergency lockdown mode

</td>
<td width="50%">

**🎵 Music**
- Lavalink v4 powered playback
- YouTube, SoundCloud, JioSaavn search
- Queue, loop, autoplay, shuffle
- Seek, rewind, forward controls
- Fully configurable via `.env`

</td>
</tr>
<tr>
<td>

**⚙️ Management**
- Moderation — ban, kick, mute, warn, lock, jail, and more
- Full logging system
- Reaction roles, vanity roles, invite tracker
- Tickets, giveaways, verification
- Join-to-create voice channels

</td>
<td>

**🌐 Dashboard**
- Discord OAuth2 login
- Per-server settings management
- Live bot stats & metrics
- Fully branded & customisable
- HTTPS via Cloudflare Tunnel (permanent URL)
- Deploys to Vercel in minutes

</td>
</tr>
<tr>
<td>

**🎉 Engagement**
- Leveling & XP system with leaderboard
- Birthday tracker
- 12+ mini-games (chess, battleship, wordle, 2048…)
- AFK system, autorole, autoresponder, sticky messages
- Counting, blackjack, slots, booster perks

</td>
<td>

**🔧 Developer**
- Application emoji auto-sync on startup
- Jishaku eval support
- Slash + prefix commands
- FastAPI backend with API key auth + rate limiting
- Cloudflare Tunnel — unlimited bandwidth, permanent URL, zero system installs
- Creator credit — **OGADI** — on the project documentation and licenses

</td>
</tr>
</table>

---

## ✦ Prerequisites

| Requirement | Version / Notes |
|---|---|
| Python | 3.10 or higher |
| Node.js | 18 or higher |
| Lavalink node | v4 |
| Discord bot token | — |
| Discord OAuth app | for dashboard login |
| Cloudflare account (free) | for HTTPS tunnel |

---

## ✦ Bot Setup

**1 — Open the project folder**
```bash
cd support-web/bot
```

**2 — Install dependencies**

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt
```

**3 — Configure the environment**

Copy `.env.example` to `.env` and fill in the values:

```env
# ── Core ──────────────────────────────────────────────────────────
TOKEN              = your_discord_bot_token
brand_name         = 'Support'

# ── Owner IDs (comma-separated) ───────────────────────────────────
OWNER_IDS          = 1365657651823771719,1466133502939365437

# ── Lavalink ──────────────────────────────────────────────────────
LAVALINK_HOST      = "your-lavalink-host"
LAVALINK_PASSWORD  = "your_password"
LAVALINK_SECURE    = "true"
LAVALINK_PORT      = ""

# ── Emoji Sync ────────────────────────────────────────────────────
EMOJI_SYNC         = "true"

# ── API / Dashboard Backend ───────────────────────────────────────
API_ENABLED        = "true"
API_PORT           = "8000"
DASHBOARD_API_KEY  = "change_this_to_a_strong_secret"
CORS_ORIGINS       = ""

# ── Cloudflare Tunnel ─────────────────────────────────────────────
TUNNEL_ENABLED     = "true"
CF_TUNNEL_TOKEN    = "your_tunnel_token"
CF_TUNNEL_URL      = "https://api.yourdomain.com"

# ── Webhooks ──────────────────────────────────────────────────────
WEBHOOK_URL        = "https://discord.com/api/webhooks/..."
```

**4 — Run the bot**

```bash
python CodeX.py
```

---

## ✦ Dashboard Setup

**1 — Install dependencies**

```bash
cd dashboard
npm install
```

**2 — Configure the environment**

Copy `.env.example` to `.env.local`:

```env
NEXT_PUBLIC_API_URL           = https://api.yourdomain.com/api/v1
NEXT_PUBLIC_DASHBOARD_API_KEY = your_shared_api_key

NEXTAUTH_URL                  = http://localhost:3000
NEXTAUTH_SECRET               = a_long_random_string

DISCORD_CLIENT_ID             = your_discord_oauth_client_id
DISCORD_CLIENT_SECRET         = your_discord_oauth_client_secret

NEXT_PUBLIC_ADMIN_IDS         = your_discord_user_id
NEXT_PUBLIC_BRAND_NAME        = "Support"
NEXT_PUBLIC_BRAND_NAME_WORD   = "SW"
```

**3 — Run locally**

```bash
npm run dev
```

Open [http://localhost:3000](http://localhost:3000)

---

## ✦ Environment Reference

### Bot — `bot/.env`

| Variable | Default | Description |
|---|---|---|
| `TOKEN` | — | Discord bot token |
| `OWNER_IDS` | — | Comma-separated owner Discord user IDs |
| `LAVALINK_HOST` | — | Lavalink server hostname (no protocol) |
| `LAVALINK_PASSWORD` | — | Lavalink password |
| `LAVALINK_SECURE` | `true` | `true` = HTTPS, `false` = HTTP |
| `LAVALINK_PORT` | _(empty)_ | Port — only needed when `LAVALINK_SECURE=false` |
| `EMOJI_SYNC` | `true` | Run application emoji sync on startup |
| `API_ENABLED` | `true` | Start the FastAPI dashboard backend |
| `API_PORT` | `8000` | Port the backend listens on |
| `DASHBOARD_API_KEY` | — | Shared secret between bot API and dashboard |
| `CORS_ORIGINS` | _(empty)_ | Extra CORS-allowed origins, comma-separated |
| `KEEPALIVE_ENABLED` | `true` | Run the built-in server-side health checker |
| `KEEPALIVE_INTERVAL` | `600` | Seconds between health checks (minimum 10) |
| `KEEPALIVE_URL` | your service `/health` | URL the checker GETs — your own service only, never discord.com |
| `WEBHOOK_URL` | — | Discord webhook for command logs |
| `TUNNEL_ENABLED` | `true` | Expose the API over HTTPS via Cloudflare Tunnel |
| `CF_TUNNEL_TOKEN` | — | Token from Cloudflare Zero Trust dashboard |
| `CF_TUNNEL_URL` | — | Your permanent public URL (e.g. `https://api.yourdomain.com`) |

### Dashboard — `dashboard/.env.local`

| Variable | Description |
|---|---|
| `NEXT_PUBLIC_API_URL` | Full URL to the bot's FastAPI backend — use Cloudflare Tunnel URL |
| `NEXT_PUBLIC_DASHBOARD_API_KEY` | Must match `DASHBOARD_API_KEY` in the bot |
| `NEXTAUTH_URL` | Your dashboard's public URL |
| `NEXTAUTH_SECRET` | Random secret for NextAuth session signing |
| `DISCORD_CLIENT_ID` | Discord OAuth2 client ID |
| `DISCORD_CLIENT_SECRET` | Discord OAuth2 client secret |
| `NEXT_PUBLIC_ADMIN_IDS` | Comma-separated Discord user IDs with admin access |
| `NEXT_PUBLIC_BRAND_NAME` | Bot name shown in the dashboard UI |
| `NEXT_PUBLIC_BRAND_NAME_WORD` | Short abbreviation shown in the dashboard |

---

## ✦ HTTPS Tunnel (Cloudflare)

The bot uses **pycloudflared** — a Python package that downloads the `cloudflared` binary automatically on first run. No CLI installs, no system packages — works on Pterodactyl and any Python host.

**Why Cloudflare over ngrok:**
- ✅ Unlimited bandwidth & requests — no monthly caps
- ✅ Permanent URL that never changes between restarts
- ✅ Free — no paid plan needed
- ✅ Zero system installs — binary downloads via Python

**Setup (browser only, no CLI needed):**

1. Go to [one.dash.cloudflare.com](https://one.dash.cloudflare.com) → **Networks → Tunnels → Create a tunnel**
2. Choose **Cloudflared**, give it a name (e.g. `support-api`), save
3. On the **Install connector** step, copy the token from the command shown:
   ```
   cloudflared tunnel run --token <COPY_THIS>
   ```
4. Go to **Public Hostname** tab → add a hostname:
   - Subdomain: `api` · Domain: `yourdomain.com` · Service: `http://localhost:8000`
5. Add to `bot/.env`:
   ```env
   CF_TUNNEL_TOKEN = "eyJhIjoiXXXX..."
   CF_TUNNEL_URL   = "https://api.yourdomain.com"
   ```

On every startup the console prints:
```
◈ Tunnel: cloudflared binary ready — starting tunnel on port 8000…
◈ Tunnel: API is live at  https://api.yourdomain.com
  ↳ NEXT_PUBLIC_API_URL = https://api.yourdomain.com/api/v1
```

---

## ✦ Deploy Support Bot on Render

This repository includes a `render.yaml` Blueprint for Render. It creates two
web services from the same repository:

- `support-web-api`: the Discord bot **and** the protected FastAPI dashboard API
  (one process — every API route reads the live bot client, so the bot cannot be
  moved to a background worker without rewriting the API)
- `support-web-dashboard`: the Next.js dashboard

### 1. Connect GitHub repository

Push this folder to a GitHub repository and create a new **Render Blueprint**
from it (Dashboard → New → Blueprint). Select the repository and apply the
`render.yaml` in this folder.

### 2. Configure Root Directory

```text
bot
```

`render.yaml` already sets `rootDir: bot` for the API service and
`rootDir: dashboard` for the dashboard service — no manual edit needed.

### 3. Configure Start Command

For the bot service (root directory `bot`):

```bash
python CodeX.py
```

Do **not** use `python bot/CodeX.py` — the root directory already points at
`bot`, so that path would not exist. The health check path is `/health`.

### 4. Add Environment Variables

Secrets are marked `sync: false` in `render.yaml` and must be filled in when
the Blueprint is applied. Never put a real token in `render.yaml`, `.env`,
`README.md` or the source code.

| Variable | Required | Description |
|---|---|---|
| `TOKEN` | ✅ | Discord bot token. Missing/invalid → the bot logs a clear `ERROR` and exits instead of looping. |
| `DASHBOARD_API_KEY` | ✅ (for the dashboard) | Shared secret between the bot API and the dashboard |
| `OWNER_IDS` | optional | Comma-separated Discord user IDs |
| `brand_name` | optional | Bot display name (`Support`) |
| `DISCORD_STATUS` / `BOT_ACTIVITY` | optional | Presence shown by the bot |
| `API_ENABLED` | optional | `true` starts the FastAPI backend (default `true`) |
| `CORS_ORIGINS` | optional | Extra CORS origins, comma-separated |
| `TUNNEL_ENABLED` | optional | Keep `false` on Render (Render already gives the service a public URL) |
| `EMOJI_SYNC` | optional | `true` = upload/patch application emojis on startup |
| `LAVALINK_HOST` / `LAVALINK_PASSWORD` / `LAVALINK_SECURE` / `LAVALINK_PORT` | optional | Only needed for music |
| `DASHBOARD`: `NEXTAUTH_SECRET`, `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`, `NEXT_PUBLIC_DASHBOARD_API_KEY`, `NEXT_PUBLIC_ADMIN_IDS` | ✅ (dashboard) | Next.js + Discord OAuth2 login |

The API service automatically listens on Render's `$PORT` — no port variable
needs to be set.

Also add this redirect URI in the **Discord Developer Portal → OAuth2 → Redirects**:

```text
https://support-web-dashboard.onrender.com/api/auth/callback/discord
```
*(Replace `support-web-dashboard` with your actual Render dashboard service URL if renamed)*

### 5. Deploy

After the first deploy, open **Logs**. Expected result:

```text
========================================
SUPPORT BOT
========================================
INFO  - Starting Support...
INFO  - Loading configuration...
INFO  - Loading configuration... done
INFO  - API server starting on port 10000
INFO  - Connecting to Discord...
INFO  - Loading cogs...
INFO  - Discord connected
INFO  - Support is online.
INFO  - Discord connection established.
```

### Health check

`GET /health` (used by Render, public, no secrets):

```json
{ "status": "ok", "service": "Support", "discord": "connected" }
```

While the gateway is temporarily down the endpoint stays HTTP 200 (so Render
does not restart a working process) but reports honestly:

```json
{ "status": "degraded", "service": "Support", "discord": "disconnected" }
```

`HEAD` is answered on `/`, `/health` and `/api/status` as well, for uptime
monitors that probe with HEAD.

### Service status

`GET /api/status` (public, no secrets) separates the **web service** from the
**Discord gateway** — one can be up while the other is down:

```json
{
  "service": "Support",
  "web": { "status": "online" },
  "discord": { "status": "online", "connected": true },
  "keepalive": { "result": "healthy", "http_status": 200, "last_checked": "14:03:11", "response_ms": 18 },
  "guilds": 3,
  "users": 25
}
```

`guilds` / `users` are only present while the gateway is ready — the API never
invents counts. `discord.status` is `online` | `starting` | `offline`.

### KeepAlive (built-in health checker)

One asyncio task per process (started once in `main()`, never from `on_ready`,
so reconnects cannot create duplicate timers) GETs `KEEPALIVE_URL` every
`KEEPALIVE_INTERVAL` seconds and **only logs the result**:

```
[14:03:11] ✓ KeepAlive: 200 OK — Support is reachable (18ms)
[14:13:11] ✖ KeepAlive: 404 Not Found — Support is unreachable (12ms)
```

It never restarts the bot, never opens a browser, never touches discord.com,
and never exposes tokens. The current state is also served under
`keepalive` in `/api/status`.

### Reliability behaviour

| Situation | What happens |
|---|---|
| `TOKEN` missing/invalid | `ERROR - TOKEN environment variable is missing.` → process exits; fix the variable and redeploy |
| Temporary network/DNS/Discord outage at startup | Bounded exponential backoff (1s → 30s, max 7 attempts), then non-zero exit so **Render** restarts the service with its own pacing |
| Gateway disconnect during normal operation | discord.py reconnect/resume — no code needed; logs show `WARNING - Discord gateway disconnected...` then `INFO  - Discord session resumed successfully.` |
| One cog fails to load | That cog is skipped and logged (`WARNING - 1 cog(s) failed to load: ...`); the rest of the bot keeps working |
| Whole cog package fails to load | Fatal `ExtensionLoadError` → clean error log and non-zero exit (the bot never pretends to be healthy) |
| Command raises an error | Centralised handler in `cogs/events/Errors.py` replies with a clean message; the stack trace stays in the Render logs |
| Render deploy / stop (SIGTERM) | Graceful shutdown: tasks cancelled, API server stopped, Discord connection closed, exit code 0 |
| Process crashes | Render detects the exit and restarts the service, which then reconnects to Discord |

There is **no self-ping of discord.com** and no fake activity: uptime comes
from the Render service staying up plus discord.py's own gateway reconnect
logic. The only built-in pinger is KeepAlive, which checks **our own**
`/health` URL and merely reports what it saw.

### Uptime expectations (read this)

Code alone cannot guarantee 24/7 uptime. Continuous operation also depends on:

- the Render instance type/plan (a plan that **sleeps** will take the bot offline)
- Render, Discord, database and external API availability
- network conditions and correct environment variables

If continuous operation is required, use a Render instance type that never
sleeps (paid instance types) and keep `healthCheckPath: /health`.

### Required Render secrets

`TOKEN`, `DASHBOARD_API_KEY`, `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`, and
`NEXTAUTH_SECRET` must be set as Render environment variables. Never commit a
`.env` file or a Discord token to the repository.

> **Note:** the bot stores its data in local SQLite files (`bot/db`, `bot/jsondb`).
> On Render the filesystem is ephemeral — those files are recreated on every
> deploy/restart unless you attach a Render Disk and point the bot at it.

## ✦ Deployment

### 🤖 Bot — any Python host

1. Upload the entire `bot/` folder to your host (Pterodactyl, Render, Railway, Fly.io, VPS…)
2. Set the start command to `python CodeX.py`
3. Add all environment variables
4. `pycloudflared` downloads the binary automatically on first run — no extra steps

> Recommended free/cheap hosts: Render · Railway · Fly.io · VPS
>
> ⭐ **[NexioHost](https://nexiohost.in)** — Premium bot hosting, built for Discord bots. Fast, reliable, and affordable.

### 🌐 Dashboard — Vercel

1. Go to [vercel.com](https://vercel.com) → **Add New Project** → connect your GitHub repo
2. Set root directory to `dashboard/`
3. Add all environment variables under **Settings → Environment Variables**
4. Add the OAuth redirect URI in Discord Developer Portal:
   ```
   https://your-app.vercel.app/api/auth/callback/discord
   ```
5. Hit **Deploy** — done ✓

---

## ✦ Emoji Sync

Runs automatically on startup when `EMOJI_SYNC=true`:

```
★ Starting Application Emoji Sync — 144 unique emojis found in emoji.py
◈ Found 144 templates | Application hosts 202 emojis
↑ Uploading: ztick  (not in application emojis)
✔ Uploaded: ztick  [saved as ID: 1234567890]
✔ emoji.py patched in-place to reflect current API state.
★ Restarting bot to load updated emoji IDs...
```

| Event | Action |
|---|---|
| New emoji found | Uploaded to application, ID written to `emoji.py` |
| Stale ID detected | `emoji.py` patched automatically |
| No changes | Sync completes instantly, no restart |
| After any patch | Bot restarts itself so fresh IDs are live |

---

## ✦ Troubleshooting

| Problem | Fix |
|---|---|
| Bot fails to start | Check `TOKEN` is set and bot has correct gateway intents |
| Music not working | Verify `LAVALINK_HOST`, `LAVALINK_SECURE`, and `LAVALINK_PORT` |
| Dashboard auth error | Check Discord OAuth client ID/secret and redirect URI |
| Dashboard can't load data | Confirm `API_ENABLED=true`, bot is running, `NEXT_PUBLIC_API_URL` is correct |
| Emojis showing as plain text | Run with `EMOJI_SYNC=true` once to upload and patch IDs |
| CORS errors from dashboard | Add your Vercel URL to `CORS_ORIGINS` in `bot/.env` |
| Tunnel not starting | Check `CF_TUNNEL_TOKEN` is valid and `pycloudflared` is installed |
| Tunnel URL changed | Set `CF_TUNNEL_URL` — named tunnels always produce the same URL |

---

## ✦ Security

- Never commit `.env` files — `.gitignore` already covers them
- Use a strong, unique `NEXTAUTH_SECRET` and `DASHBOARD_API_KEY`
- Rotate any secret that gets accidentally exposed
- The bot API is always behind an API key — never expose it without one

---

<div align="center">

## ✦ Support

*Built for protection. Designed for style.*

**Created by OGADI** · [Discord Server](https://discord.gg/UVRWygSpJq)

<a href="https://discord.gg/UVRWygSpJq"><img src="https://img.shields.io/badge/Discord-Join_Server-5865F2?style=for-the-badge&logo=discord&logoColor=white" alt="Support Web Discord Server"/></a>

<p>
  <a href="https://discord.gg/UVRWygSpJq"><img src="https://img.shields.io/badge/Discord-Join_Server-5865F2?style=for-the-badge&logo=discord&logoColor=white"/></a>
  <a href="https://nexiohost.in"><img src="https://img.shields.io/badge/⭐%20PREMIUM%20HOSTING-NexioHost-FFD700?style=for-the-badge&labelColor=1a1a2e&color=FFD700&logoColor=FFD700"/></a>
</p>

© 2026 OGADI — MIT License

</div>
"# botall" 
