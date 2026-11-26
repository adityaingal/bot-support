# Repair Report — Support Discord Bot

Baseline: `823ef0a4d39890f93e289e8452178586edf41652`  
Canonical source: `bot/`  
Stale duplicate (not patched): `support-web/bot/`  
Date: 2026-11-27

## Scope and method

The repository was audited, then repaired in place. The three pre-existing
modified SQLite files were treated as user data and were **not** opened for
writes or overwritten by the repair:

- `bot/db/fastgreet.db`
- `bot/db/rr.db`
- `bot/db/ticket.db`

`bot/.env` was never read for values or modified. No credentials, webhook URLs,
or tokens appear in this report or in the new source files.

## Repairs

### 1. `msg` / `say` command `UnboundLocalError`

- **Original defect:** `bot/cogs/commands/say.py` assigned `dest` only after a
  successful send, but the `discord.Forbidden` handler referenced `dest`.
- **Root cause:** control-flow ordering; the error path could run before the
  variable existed. Generic errors also echoed raw exception text to Discord.
- **Change:** `dest` is computed before the send attempt. `Forbidden` now reports
  the destination safely; unexpected exceptions are logged to the console via
  `support.say` and the Discord response contains no internal detail.
- **Verification:** `bot/tests/test_say_regression.py` (3 tests) covers forbidden,
  success, and generic failure. Result: **3 passed**.

### 2. Duplicate FastAPI routes

- **Original defect:** `GET /api/v1/guilds/{guild_id}/welcome`,
  `PATCH /api/v1/guilds/{guild_id}/welcome`, and
  `GET /api/v1/guilds/{guild_id}/autoreact` were each registered twice in
  `bot/api/routes/guilds.py`. Starlette dispatches the first registration, so
  the later handlers were dead code.
- **Change:** removed the three later registrations and merged the useful
  serialization behaviour (`.json(exclude_none=True)` compatibility) into the
  surviving handlers through a small helper. Also removed an unreachable second
  `return` in the tickets handler.
- **Verification:** `bot/tests/test_api_guilds_regressions.py` asserts route
  uniqueness and the merged serialization behaviour. Full suite passes.

### 3. Ticket `staff_roles` database error

- **Original defect:** `PATCH /api/v1/guilds/{guild_id}/tickets` wrote
  `guild_configs.staff_roles`, a column that does not exist in the live schema.
- **Root cause:** the API assumed a column that the ticket cog stores elsewhere
  (`ticket_categories.notified_roles`).
- **Change:** the PATCH now updates `ticket_categories.notified_roles`, preserving
  the existing precedence where explicitly supplied `categories` win. No schema
  was changed and no live DB was modified.
- **Verification:** regression tests copy the real schema into a temporary DB and
  assert the write succeeds. Result: **2 dedicated tests passed**.

### 4. J2C / reaction-role split-brain database paths

- **Original defect:** API used root `j2c_data.db` / `rr.db`; cogs used
  `db/j2c_data.db` / `db/rr.db`. Root files were absent, so API reads created
  empty databases and missed live cog data.
- **Change:** added `bot/utils/db_paths.py::resolve_db_path()` and routed the API,
  J2C cog, and reaction-role cog through it. Legacy root-only installations keep
  working. `bot/utils/db_backup.py` staging now preserves relative paths so root
  and `db/` copies with the same basename cannot overwrite each other.
- **Verification:** path-resolution, API-usage, and staging-collision tests were
  added. Result: **passing**.

### 5. Access-control bypass after owner-bypass wrapping

- **Original defect:** `owner_bypass._wrap()` replaced command checks with a
  wrapper whose closure no longer exposed the `has_permissions(...)` dict.
  `access_control._permission_requirements()` scanned only direct closure cells,
  so many privileged prefix commands were no longer detected by the global gate.
  Slash commands had no equivalent global gate.
- **Change:**
  - `owner_bypass._wrap()` uses `functools.wraps`, preserving `__wrapped__`.
  - `access_control._permission_requirements()` walks `__wrapped__` chains with
    cycle protection.
  - Added `check_interaction_access()` and registered it on
    `CommandTree.interaction_check` in `bot/core/zyrox.py`. Denials are ephemeral
    and marked to avoid double responses.
- **Verification:** `bot/tests/test_access_control_regressions.py` (11 tests plus
  6 subtests) covers wrapped requirements, subcommands, prefix allow/deny,
  interaction allow/deny, and tree registration. Result: **passing**.

### 6. Console-only internal diagnostics

- **Original defect:** internal activity was split between raw `print()` calls,
  differently formatted helpers, and automatic Discord messages:
  - `CodeX.py` posted guild-join announcements to a hardcoded log channel, DM'd
    owners, posted to a webhook, and logged command execution to a webhook.
  - `cogs/events/on_guild.py` created a second `zyrox()` at import time, used a
    hardcoded channel ID, and sent join/remove embeds plus a "Thanks for adding
    me!" embed to `general`.
  - Music lifecycle events posted "Queue Ended" and autoplay-failure messages to
    Discord.
- **Change:**
  - Added `bot/utils/logging_setup.py`: one `support` logger, timestamped and
    colourised formatter, `SUPPORT_LOG_LEVEL` control, no secrets.
  - `CodeX.py` uses that logger; guild join and command completion are now
    console-only. The ASCII startup banner was removed.
  - `cogs/events/on_guild.py` was rewritten as console-only listeners with no
    second bot instance and no hardcoded channel IDs.
  - `cogs/events/auto.py` no longer fetches the audit log to DM the person who
    added the bot a welcome embed with a placeholder website URL.
  - Music node connect/disconnect/reconnect and queue-completion diagnostics now
    go to the console; automatic queue-end and autoplay-failure Discord messages
    were removed. Functional playback responses initiated by user commands stay.
  - Routed AutoSetup, Cloudbreaker, DB health, DB backup, HTTP, keepalive,
    jsonio, emoji sync, and music helper logs through the shared logger.
  - HTTP rate-limit logs now redact Discord webhook URLs.
- **Verification:** `bot/tests/test_console_only_regressions.py` asserts the
  formatter shape, absence of the old hardcoded IDs, absence of Discord sends in
  guild lifecycle listeners, console-only command completion, and removal of
  automatic queue-end announcements. Result: **passing**.

### 7. Per-guild statistics configuration

- **Original defect:** `CodeX.py:270-272` hardcoded three channel IDs. They
  silently no-oped in every other guild and leaked one operator's layout into
  source control.
- **Change:** added `bot/utils/stats_config.py`, an additive `guild_stats_channels`
  table in `db/stats.db`. Added `/statsconfig` (shows current values when
  invoked alone) and `/statsconfig set` (admin-only, guild-only). The stats loop now
  reads configured guilds instead of global constants. Legacy IDs can be imported
  once via `STATS_GUILD_ID` plus the three legacy env names.
- **Verification:** `StatsConfigTests` cover set/get/iterate and explicit clears
  with a temporary DB. Source tests assert the hardcoded IDs are gone. Result:
  **passing**.

### 8. Functional operator dashboard

- **Original defect:** docs described a Next.js dashboard that did not exist;
  only a small inline status page was served.
- **Change:** added `dashboard/index.html`, `dashboard/assets/styles.css`,
  `dashboard/assets/app.js`, and `dashboard/README.md`. FastAPI now serves the
  SPA from `/dashboard` with assets at `/dashboard-assets`, falling back to the
  inline page when the directory is absent. The SPA has real API calls for
  overview/status, guild selection, prefix, automod, tickets, welcome,
  autoreact, antinuke, leveling, verification, logging, admin config, and raw
  status. Unsupported features are labelled **Unavailable**, not faked.
  API keys are entered by the operator and sent as Bearer headers; no key is
  embedded in source.
- **Verification:** `test_api_downtime.py` asserts the SPA and JS asset are
  served even during an edge ban. `node --check dashboard/assets/app.js` passes.

### 9. Public `?netcheck=1` could mutate REST breaker state

- **Original defect:** unauthenticated `GET /api/status?netcheck=1` called
  `_probe_discord()`, which could call `cloudbreaker.report_ban()` and suppress
  Discord REST for the full `Retry-After`.
- **Change:** netcheck now requires `Authorization: Bearer <DASHBOARD_API_KEY>`.
  Public `/api/status` remains read-only. The dashboard netcheck button sends
  the Bearer header.
- **Verification:** `test_public_netcheck_is_rejected_before_probing` asserts a
  401 before any outbound probe. Result: **passing**.

### 10. Readiness vs liveness, startup ordering, shutdown cleanup

- **Original defects:** the uvicorn thread started at module import, before
  `main()` validated/restored databases; `/health` was the only health surface
  and was liveness-only; the API thread and cloudbreaker tasks were signalled
  but never joined/cancelled on shutdown.
- **Changes:**
  - API thread and Cloudflare tunnel now start from `main()` **after** DB
    validation/migrations/restore. `fastapi_app.state.ready` becomes true only
    then.
  - Added `GET /ready`: 503 while starting, 200 once databases are ready.
    `GET /health` remains liveness (200 during a Discord outage) so Render
    does not restart a healthy web service.
  - `shutdown()` sets readiness false, cancels cloudbreaker's probe/warmup
    tasks (`cloudbreaker.stop()`), and joins the uvicorn thread with a
    bounded 5-second timeout.
- **Verification:** `test_runtime_hardening.py` covers the 503→200 readiness
  transition, task cleanup, and that `/health` stays 200 while not ready.

### 11. NaN latency caused HTTP 500s

- **Original defect:** `bot.latency` is `NaN` before the first heartbeat ACK;
  `bot.latency * 1000` in `/api/v1/bot/status`, `/api/v1/bot/info`, and
  `/api/v1/admin/stats` could not be JSON-serialized.
- **Change:** added `api/latency.py::latency_ms()`, which converts finite
  non-negative values and reports `0.0` for `NaN`/`inf`/`None`/negatives. All
  three routes now use it.
- **Verification:** `LatencyTests` covers NaN, ±inf, `None`, invalid string,
  negative, and a valid 0.125 s value.

### 12. CORS and fake `dev_id` authorization

- **Original defects:** CORS allowed a placeholder Vercel domain and every
  `*.onrender.com` origin with credentials; `PATCH /api/v1/admin/config`
  accepted a browser-supplied `dev_id` and claimed it proved developer identity.
- **Changes:**
  - CORS defaults to localhost only; other origins must be listed explicitly
    in `CORS_ORIGINS`. Credentials are disabled and methods/headers restricted.
  - Removed `dev_id` from the schema, route, and dashboard UI. `admin_ids` is
    documented as display preference data; real authorization is the shared
    operator API key on every `/api/v1` route.
- **Verification:** `test_runtime_hardening.py` asserts an unconfigured origin
  gets no CORS header, a configured origin does, admin changes succeed without
  a `dev_id`, and protected routes still return 401 without the key.

### 13. Remaining hardcoded guild/channel IDs in cogs

- **Original defects:** `cogs/commands/np.py` bound a no-prefix role and logs
  to one operator's hardcoded guild/channels; `extra.py` sent bug reports to a
  hardcoded channel (and crashed when it was unavailable). Boost add/remove
  also pinged owners and published automatic announcement messages.
- **Changes:** added `utils/guild_features.py` with an additive per-guild
  `guild_features` table and one-time legacy env import. Added
  `/featuresconfig` and `/featuresconfig set`. `np.py` resolves role/log
  destinations from configuration with fallbacks; `extra.py` reports an
  actionable "not configured" response instead of raising. Boost lifecycle
  events now log to the console only.
- **Verification:** source tests assert the old numeric IDs are gone from both
  cogs; `FeatureConfigTests` cover set/get/clear with a temporary DB.

### 14. Live DM events crashed guild-only listeners

- **Original defect (reported from Render logs):** DMs have `message.guild = None`,
  but `on_message`/`on_message_delete` handlers in counting, custom roles,
  giveaways, and five automod modules read `.guild.id` immediately. The `help`
  command also called `getConfig(ctx.guild.id)` in DMs, and music commands read
  `ctx.author.voice` on a plain `User`. This produced repeated
  `AttributeError: 'NoneType' object has no attribute 'id'` errors.
- **Changes:** added early DM guards to all eight guild-only listeners; `help`
  now uses the default `>` prefix in DMs without writing a bogus prefix row;
  `Music.cog_check` rejects DMs with a clean `NoPrivateMessage` response;
  `CommandInvokeError` now always logs the full traceback (it previously did so
  only for Discord HTTP errors).
- **Verification:** `test_dm_event_regressions.py` checks the guard position in
  every affected listener, verifies `Music.cog_check` rejects DMs and allows
  guilds, checks the DM help fallback, and asserts full traceback logging.

### 15. Embedded third-party credentials

- **Original defect:** GIPHY and Spotify credentials were embedded directly in
  `fun.py` and `music.py`. They were reachable in source control rather than in
  the private environment.
- **Changes:** the cogs now read `GIPHY_API_KEY`, `SPOTIFY_CLIENT_ID`, and
  `SPOTIFY_CLIENT_SECRET` from the environment. Missing values fail closed:
  GIF commands use the existing "try later" response, and Spotify links report
  an unavailable integration while the exception is logged to the console.
  Placeholder entries were added to `bot/.env.example`, `CONFIGURATION.md`, and
  `SECURITY.md`. The previously embedded values must be rotated.
- **Verification:** source tests assert that no literal credential assignments
  remain in those cogs and that the environment variable names are documented.

### 16. JSON defaults and game lifecycle drift

- **Original defect:** `load_json()` returned defaults for missing files but
  did not create them, so several features relied on paths that did not exist.
  `save_json()` also failed when a parent directory was absent. TypeRacer used
  `Font.getsize_multiline()`, removed in Pillow 10, and several game wrappers
  relied on unbounded view waits.
- **Changes:** JSON reads now atomically create missing files with the default
  document, writes create parent directories and use an atomic replace, and
  returned defaults are deep copies. TypeRacer uses `getbbox()` on modern
  Pillow with a legacy fallback. `wait_for_delete()` defaults to 300 seconds,
  and all game `start()` calls now pass an explicit timeout.
- **Verification:** functional tests cover missing-file creation, parent
  creation, default isolation, and atomic writes. Source tests assert the
  Pillow API is compatible and that every game wrapper passes a timeout.

## Verification commands and results

```text
python -m compileall -q bot                       -> exit 0
python -m pytest -q bot/tests                     -> 118 passed, 1 warning, 27 subtests passed
node --check dashboard/assets/app.js              -> exit 0
git diff --check                                  -> exit 0 (one LF/CRLF advisory only)
```

The single warning is the pre-existing `audioop` deprecation emitted by
`discord.py` on Python 3.11. The CRLF advisory is cosmetic: one rewritten file
uses LF while the repository stores CRLF; no whitespace errors were reported.

## Install and run

```powershell
cd bot-support
python -m venv bot/.venv
.\bot\.venv\Scripts\Activate.ps1
pip install -r bot/requirements.txt
# create bot/.env with TOKEN, DASHBOARD_API_KEY and OWNER_IDS (never commit it)
cd bot
python CodeX.py
```

Visit `http://localhost:8000/dashboard` (or `$PORT`). On Render, deploy the
root `render.yaml`; it uses `rootDir: bot`, `startCommand: python CodeX.py`,
`healthCheckPath: /health`, and `PYTHON_VERSION: 3.11.9`.

## Changed-file summary

Modified:

- `README.md`
- `bot/CodeX.py`
- `bot/api/routes/guilds.py`
- `bot/api/routes/bot.py`
- `bot/api/routes/admin.py`
- `bot/api/schemas.py`
- `bot/api/server.py`
- `bot/cogs/commands/j2c.py`
- `bot/cogs/commands/counting.py`
- `bot/cogs/commands/customrole.py`
- `bot/cogs/commands/giveaway.py`
- `bot/cogs/commands/help.py`
- `bot/cogs/commands/music.py`
- `bot/cogs/commands/reactionroles.py`
- `bot/cogs/commands/say.py`
- `bot/cogs/commands/np.py`
- `bot/cogs/commands/extra.py`
- `bot/cogs/events/on_guild.py`
- `bot/cogs/events/auto.py`
- `bot/cogs/events/Errors.py`
- `bot/cogs/automod/anticaps.py`
- `bot/cogs/automod/anti_emoji_spam.py`
- `bot/cogs/automod/anti_invites.py`
- `bot/cogs/automod/anti_mass_mention.py`
- `bot/cogs/automod/antispam.py`
- `bot/core/zyrox.py`
- `bot/tests/test_api_downtime.py`
- `bot/utils/access_control.py`
- `bot/utils/auto_setup.py`
- `bot/utils/cloudbreaker.py`
- `bot/utils/db_backup.py`
- `bot/utils/dbhealth.py`
- `bot/utils/http.py`
- `bot/utils/jsonio.py`
- `bot/utils/keepalive.py`
- `bot/utils/owner_bypass.py`
- `bot/utils/sync_emojis.py`

Added:

- `bot/tests/test_access_control_regressions.py`
- `bot/tests/test_api_guilds_regressions.py`
- `bot/tests/test_console_only_regressions.py`
- `bot/tests/test_dm_event_regressions.py`
- `bot/tests/test_say_regression.py`
- `bot/tests/test_runtime_hardening.py`
- `bot/api/latency.py`
- `bot/utils/db_paths.py`
- `bot/utils/logging_setup.py`
- `bot/utils/stats_config.py`
- `bot/utils/guild_features.py`
- `dashboard/index.html`
- `dashboard/assets/styles.css`
- `dashboard/assets/app.js`
- `dashboard/README.md`
- `docs/inventory.json`
- `ARCHITECTURE.md`, `SECURITY.md`, `TESTING.md`, `DEPLOYMENT.md`,
  `CONFIGURATION.md`, `DATABASE.md`, `API.md`

Untouched by design: `bot/db/*.db` content, `bot/.env`, `support-web/bot/`.
The three databases already showed as modified in the baseline working tree;
their bytes were not changed by this repair.

## Audit coverage

`docs/inventory.json` was generated from the canonical `bot/` tree (excluding
`.venv` and `__pycache__`) and contains 226 Python modules, 69 command modules,
18 antinuke modules, 6 automod modules, 10 event modules, 25 game modules,
4 API route modules, 39 SQLite files, and the full 52-route OpenAPI inventory.
Earlier revisions incorrectly reported zero game modules; the inventory
generator now counts `bot/games/` and `bot/games/button_games/` recursively and
the report no longer claims the subsystem is absent.

Subsystem review results:

- **Music/Wavelink:** node preflight/retry behaviour preserved; lifecycle and
  queue-end diagnostics moved to console; automatic Discord announcements removed.
- **Antinuke/Automod:** modules inventoried and raw error `print()` calls
  confirmed console-only; DM guards added to the five `on_message` automod
  modules after live logs showed DM-triggered `NoneType` errors. No live event
  matrix was executed.
- **Games:** `bot/cogs/commands/Games.py` wires the reaction and button game
  engines in `bot/games/`. Missing view timeouts and the Pillow 10 font API
  drift were repaired; live game sessions were not exercised.
- **Performance:** cached media-channel lookups, command-tree sync hashing,
  per-guild config iteration, and bounded task/connection cleanup were reviewed.
- **Per-guild config:** stats and feature destinations are now guild-scoped;
  other subsystems still use their existing per-guild DB columns.

## Remaining limitations

- Discord OAuth2 is **not** implemented: no OAuth client ID/secret/callback is
  configured in this repository. Dashboard auth is a single shared operator
  API key with no per-user identity or audit trail.
- A real Discord gateway login and real Lavalink node were not available in the
  test environment. Gateway lifecycle and music playback were verified by code
  review and mocked tests only, not against live Discord/Lavalink.
- `/health` remains liveness-only by design so Render does not restart a
  working HTTP service during a transient Discord outage. `/ready` is the
  separate readiness signal.
- Shared-key authorization remains: all `/api/v1` routes are protected by one
  operator key, with no per-user identity or audit trail. The fake `dev_id`
  control was removed, not replaced with real OAuth.
- Many legacy cogs still use bare `except:` clauses and unstructured
  `print()` calls. They are console-only and were not rewritten wholesale;
  this remains a maintainability debt, not a Discord-side debug leak.
- Full antinuke/automod behaviour was inventoried but not exhaustively
  exercised with live Discord events. There are no game cogs in `bot/`.
  See `TESTING.md` and `SECURITY.md`.
