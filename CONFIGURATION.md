# Configuration

All configuration is environment-based. Local development uses `bot/.env`
(never committed). `utils/config.py` supplies branding defaults.

## Required

| Variable | Meaning |
|---|---|
| `TOKEN` | Discord bot token. Startup exits with code 1 if missing. |
| `DASHBOARD_API_KEY` | Bearer key for `/api/v1/**` and `/api/status?netcheck=1`. Returns 500 from protected routes if unset. |
| `OWNER_IDS` | Comma-separated Discord user IDs allowed by owner checks. |

## Branding / runtime

`brand_name`, `CREATOR_NAME`, `CREATOR_ID`, `SUPPORT_SERVER_URL`,
`DISCORD_STATUS`, `BOT_ACTIVITY`, `API_ENABLED`, `PORT`, `API_PORT`,
`PYTHON_VERSION`, `SUPPORT_LOG_LEVEL`, `CORS_ORIGINS`, `KEEPALIVE_ENABLED`,
`KEEPALIVE_INTERVAL`, `KEEPALIVE_URL`.

`SUPPORT_LOG_LEVEL` controls the shared console logger (default `INFO`).

## Music

`LAVALINK_HOST`, `LAVALINK_PORT`, `LAVALINK_PASSWORD`, `LAVALINK_SECURE`.
Wavelink connects at startup and can be reconnected with the existing `lr`
command. Without a node, music commands report "node isn't ready" rather than
faking playback.

`SPOTIFY_CLIENT_ID` and `SPOTIFY_CLIENT_SECRET` enable Spotify link lookup in
music commands. Without them, Spotify links report that the integration is
unavailable; no placeholder credentials are embedded in source.

## Optional third-party APIs

`GIPHY_API_KEY` enables GIF lookup. Without it, GIF commands return the normal
"try later" response instead of calling the API with an embedded key.

## Database persistence

`RENDER_DISK_PATH`, `DB_BACKUP_WEBHOOK_URL`, `DB_BACKUP_INTERVAL`,
`DB_BACKUP_AUTO_RESTORE`.

## One-time legacy imports

The old build used global hardcoded IDs. They are no longer read at runtime;
only imported once into per-guild tables when those tables are first created:

| Environment | Imported into |
|---|---|
| `STATS_GUILD_ID`, `SERVER_COUNT_CHANNEL_ID`, `USER_COUNT_CHANNEL_ID`, `LOG_CHANNEL_ID` | `db/stats.db` → `guild_stats_channels` |
| `FEATURES_GUILD_ID`, `NO_PREFIX_ROLE_ID`, `NO_PREFIX_LOG_CHANNEL_ID`, `BUG_REPORT_CHANNEL_ID` | `db/feature_config.db` → `guild_features` |

After import, use the commands below. Values are stored per guild, so other
guilds no longer inherit one operator's layout.

## Operator commands introduced by the repair

| Command | Access | Purpose |
|---|---|---|
| `/statsconfig` / `/statsconfig set` | guild administrator | Set/clear this guild's server/user count and join-leave log channels. |
| `/featuresconfig` / `/featuresconfig set` | guild administrator | Set/clear this guild's no-prefix role, no-prefix log channel, and bug-report channel. |

Existing commands, aliases, and permissions were preserved; no command was
removed or renamed.
