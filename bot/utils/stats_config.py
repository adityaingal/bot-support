"""Per-guild configuration for statistics/log channels.

The old bot used three global hardcoded channel IDs.  This module replaces
them with a small, additive SQLite table in ``db/stats.db``.  Existing rows
and other tables in that file are untouched.

Environment fallback (for operators upgrading from the hardcoded version):

    STATS_GUILD_ID=<guild where the legacy channels live>
    SERVER_COUNT_CHANNEL_ID=<channel id>
    USER_COUNT_CHANNEL_ID=<channel id>
    LOG_CHANNEL_ID=<channel id>

Legacy values are imported once, when the table is created.  All runtime
decisions read the table, never the environment directly.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from typing import Iterator, NamedTuple

BOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BOT_DIR, "db", "stats.db")
TABLE = "guild_stats_channels"


class StatsConfig(NamedTuple):
    guild_id: int
    server_count_channel_id: int | None
    user_count_channel_id: int | None
    log_channel_id: int | None


def _env_int(name: str) -> int | None:
    raw = (os.getenv(name) or "").strip()
    if not raw or not raw.isdigit():
        return None
    return int(raw)


def ensure_table() -> None:
    """Create the additive table and import legacy env values once."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {TABLE} (
                guild_id INTEGER PRIMARY KEY,
                server_count_channel_id INTEGER,
                user_count_channel_id INTEGER,
                log_channel_id INTEGER
            )
            """
        )
        legacy_guild = _env_int("STATS_GUILD_ID")
        legacy = (
            _env_int("SERVER_COUNT_CHANNEL_ID"),
            _env_int("USER_COUNT_CHANNEL_ID"),
            _env_int("LOG_CHANNEL_ID"),
        )
        if legacy_guild and any(value is not None for value in legacy):
            conn.execute(
                f"""
                INSERT OR IGNORE INTO {TABLE}
                    (guild_id, server_count_channel_id, user_count_channel_id, log_channel_id)
                VALUES (?, ?, ?, ?)
                """,
                (legacy_guild, *legacy),
            )
        conn.commit()


def get(guild_id: int) -> StatsConfig | None:
    """Return stored channel IDs for one guild, or ``None`` if unset."""
    ensure_table()
    with closing(sqlite3.connect(DB_PATH)) as conn:
        row = conn.execute(
            f"""SELECT guild_id, server_count_channel_id, user_count_channel_id,
                       log_channel_id
                FROM {TABLE} WHERE guild_id = ?""",
            (guild_id,),
        ).fetchone()
    if row is None:
        return None
    return StatsConfig(*row)


def iter_configured() -> Iterator[StatsConfig]:
    """Yield every guild with at least one configured channel."""
    ensure_table()
    with closing(sqlite3.connect(DB_PATH)) as conn:
        rows = conn.execute(
            f"""SELECT guild_id, server_count_channel_id, user_count_channel_id,
                       log_channel_id
                FROM {TABLE}
                WHERE COALESCE(server_count_channel_id, user_count_channel_id,
                               log_channel_id) IS NOT NULL
                ORDER BY guild_id"""
        ).fetchall()
    for row in rows:
        yield StatsConfig(*row)


def set_channels(
    guild_id: int,
    *,
    server_count_channel_id: int | None = None,
    user_count_channel_id: int | None = None,
    log_channel_id: int | None = None,
) -> None:
    """Store channel IDs for ``guild_id`` (``None`` clears that field)."""
    ensure_table()
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute(
            f"""
            INSERT INTO {TABLE}
                (guild_id, server_count_channel_id, user_count_channel_id, log_channel_id)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
                server_count_channel_id=excluded.server_count_channel_id,
                user_count_channel_id=excluded.user_count_channel_id,
                log_channel_id=excluded.log_channel_id
            """,
            (
                guild_id,
                server_count_channel_id,
                user_count_channel_id,
                log_channel_id,
            ),
        )
        conn.commit()
