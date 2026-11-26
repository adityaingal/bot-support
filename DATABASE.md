# Database layer

## Layout

- Canonical data lives in `bot/db/` (39 `.db` files) and `bot/jsondb/` (3 JSON files).
- Cogs historically open relative paths such as `db/anti.db`; run the bot with
  `bot/` as the working directory. On Render, `RENDER_DISK_PATH` symlinks
  `db/` to persistent storage.
- `utils/dbpool.py` pools aiosqlite connections with WAL, `synchronous=NORMAL`,
  and a 5-second busy timeout. `CodeX.py` tracks every connection and closes
  them on shutdown.

## Health and migrations

`utils/dbhealth.py` validates integrity, moves corrupt files to `.corrupt`
quarantine copies, and applies forward-only migrations. `main()` runs this
before Discord login. `dbhealth.cleanup_temp_files(max_age_hours=48)` runs
hourly from a single maintenance task.

## Canonical path resolution

J2C and reaction roles previously used root-level `j2c_data.db`/`rr.db` from
the API but `db/j2c_data.db`/`db/rr.db` from cogs. `utils/db_paths.py::resolve_db_path()`
now prefers the live `db/` copy and falls back to a legacy root copy, so API
and cogs see the same data.

## Additive tables added by the repair

| File | Table | Columns |
|---|---|---|
| `bot/db/stats.db` | `guild_stats_channels` | `guild_id`, `server_count_channel_id`, `user_count_channel_id`, `log_channel_id` |
| `bot/db/feature_config.db` | `guild_features` | `guild_id`, `no_prefix_role_id`, `no_prefix_log_channel_id`, `bug_report_channel_id` |

No existing table was altered or dropped. The three pre-existing modified
tracked databases (`fastgreet.db`, `rr.db`, `ticket.db`) were left untouched by
the repair.

## Tickets

`PATCH /api/v1/guilds/{id}/tickets` now writes `staff_roles` to
`ticket_categories.notified_roles`, matching the live schema. No schema change
was required.

## Backups

`utils/db_backup.py` stages files before upload. Staging now preserves the
relative path (root vs `db/`), preventing two files with the same basename
from overwriting each other in the backup archive. Backups and restores are
logged to the console; webhook URLs are redacted.
