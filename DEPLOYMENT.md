# Deployment

## Local

```powershell
cd bot-support
python -m venv bot/.venv
.\bot\.venv\Scripts\Activate.ps1
pip install -r bot/requirements.txt
# create bot/.env with TOKEN, DASHBOARD_API_KEY, OWNER_IDS (never commit it)
cd bot
python CodeX.py
```

From `bot/`, the API listens on `$PORT` (or `API_PORT`, default 8000) and the
bot logs into Discord. Open `http://localhost:8000/dashboard`.

## Render

Deploy the repository with the root `render.yaml`. It defines a single Python
web service:

- `rootDir: bot`
- `buildCommand: pip install --upgrade pip && pip install -r requirements.txt`
- `startCommand: python CodeX.py`
- `healthCheckPath: /health`
- `PYTHON_VERSION: 3.11.9` (must be fully qualified; bare 3.11 falls back to
  a broken 3.14 on Render)

Required secrets: `TOKEN`, `DASHBOARD_API_KEY`, `OWNER_IDS`. Optional:
`LAVALINK_*`, `RENDER_DISK_PATH`, `DB_BACKUP_WEBHOOK_URL`, `CORS_ORIGINS`.

`support-web/render.yaml` and `support-web/bot/` are stale duplicates. Do not
deploy them; the canonical service uses `bot/`.

## Startup order

1. Console logging, dotenv, token check, persistent-disk symlink, Python version.
2. cogs import, API app creation, signal handlers.
3. `main()`: DB validation + migrations + restore.
4. API thread and optional Cloudflare tunnel start; `/ready` becomes 200.
5. Discord login with bounded retries; gateway events begin.

`/health` is **liveness** (200 while the process answers, `degraded` when
Discord is disconnected) so Render does not restart a working service during
an edge ban. `/ready` is **readiness** (503 until databases are validated).
Use `/health` for Render's health check; `/ready` for operator/load-balancer
gating if needed.

## Persistent data

On Render Free, set `DB_BACKUP_WEBHOOK_URL` and `DB_BACKUP_AUTO_RESTORE=true`
to persist/restore the SQLite files through a private Discord webhook. On a
paid plan, mount a disk and set `RENDER_DISK_PATH` to its mount path; `CodeX.py`
symlinks `db/` onto it, seeding existing files on first boot.

## Shutdown

SIGTERM/SIGINT runs `CodeX.shutdown()`: cancels bot background tasks and REST
recovery timers, stops/backs up databases, signals and briefly joins the API
thread, closes the gateway, tracked aiosqlite connections, aiohttp sessions,
and Lavalink nodes.
