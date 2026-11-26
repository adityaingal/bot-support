# Architecture

## Source of truth

- **Canonical:** `bot/`
- **Stale duplicate:** `support-web/bot/` — do not patch or deploy. `render.yaml`
  uses `rootDir: bot` and `startCommand: python CodeX.py`.

## Process model

One Python process runs two event loops:

1. **Bot loop** — `asyncio.run(main())` in `bot/CodeX.py`; owns the Discord
   gateway, background tasks, database health, backup restore, and shutdown.
2. **API loop** — a daemon `uvicorn` thread started during module import via
   `create_app()`; owns FastAPI routes and its own `aiosqlite` connections.

`app.state.bot` and `api.dependencies.set_bot()` expose the same client object to
the API. Because the loops differ, database and Discord calls in API routes must
remain async and must not await bot-loop tasks directly.

## Startup sequence

1. Console logging is configured (`bot/utils/logging_setup.py`), dotenv is
   loaded, and a missing `TOKEN` exits immediately.
2. Render persistent disk symlink setup runs when `RENDER_DISK_PATH` is set.
3. Python 3.14+ is rejected (discord.py/aiohttp incompatibility).
4. Global patches are installed: aiosqlite connection tracking, Cloudflare REST
   circuit breaker, and pooled connections (`bot/utils/dbpool.py`).
5. `import cogs` eagerly imports all cog modules. A broken import is fatal;
   a broken cog constructor is skipped by `_safe_add()`.
6. The FastAPI app object is created (thread not started yet).
7. `main()` validates databases, applies migrations, restores backups if needed,
   then starts the uvicorn thread, optional Cloudflare tunnel, and sets
   `/ready` to 200. Discord login follows with bounded retries.
8. `setup_hook()` loads the `cogs` extension and jishaku.
9. `on_ready()` is one-shot: installs owner bypass, reports status, starts
   command sync, stats, emoji sync, DB backup, auto-setup, and REST probes.

## Console-only diagnostics

All internal activity uses the shared `support` logger. Format:

```text
[23:45:10] [INFO] Bot started successfully
```

Discord messages are reserved for user commands, explicit feature interactions
(tickets, moderation, welcome, verification, J2C control panels, music playback
responses). Guild join/remove, command execution, Lavalink lifecycle, database
health, API status, backup, and maintenance checks are console-only.

## Cogs

`bot/cogs/__init__.py` imports roughly 146 cogs and adds them with `_safe_add()`.
Groups: commands, events, help/category, antinuke, automod, and moderation.
See `docs/inventory.json` for the generated module list and counts.

## API

`bot/api/server.py` builds the FastAPI app. Public routes: `/`, `/health`
(liveness), `/ready` (readiness), `/api/status`, `/dashboard`, and
`/dashboard-assets/*`. All `/api/v1/...` data routes require
`Authorization: Bearer <DASHBOARD_API_KEY>`. `netcheck=1` on `/api/status`
additionally requires the Bearer key because it performs live outbound probes
and can trip the REST breaker. Latency values pass through `api/latency.py`
so `NaN` never reaches JSON.

Route modules live in `bot/api/routes/`. Request/response schemas are in
`bot/api/schemas.py`; authentication is in `bot/api/dependencies.py`.

## Data layer

- SQLite and JSON files live under `bot/db/` and `bot/jsondb/`.
- `bot/utils/dbpool.py` pools aiosqlite connections with WAL, `synchronous=NORMAL`,
  and a 5-second busy timeout.
- `bot/utils/dbhealth.py` checks integrity, quarantines corrupt files, and applies
  forward-only migrations without deleting data.
- `bot/utils/db_backup.py` uploads webhook backups and restores them safely.
- `bot/utils/db_paths.py` is the shared path resolver used by J2C and reaction
  roles to prevent root-vs-`db/` split-brain.
- `bot/utils/stats_config.py` stores per-guild stats/log channel IDs.
- `bot/utils/guild_features.py` stores per-guild no-prefix role/log and
  bug-report destinations (replaces hardcoded IDs in `np.py` and `extra.py`).

## Dashboard

`dashboard/` is a static SPA served by FastAPI. It uses the public status endpoint
for live health and the protected `/api/v1` routes for management. It is a
single-operator console using a shared API key; per-user Discord OAuth is a
documented limitation, not a fictional feature.

## Shutdown

`CodeX.shutdown()` cancels bot tasks and REST recovery timers, stops and
flushes backups, signals and briefly joins the API thread, closes the Discord
client, all tracked aiosqlite connections, Lavalink sessions, and the shared
HTTP client.
