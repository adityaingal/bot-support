"""Per-guild feature configuration (replaces operator-global hardcoded IDs).

Additive SQLite table in ``db/feature_config.db``. Existing files/tables are
never rewritten. Legacy installations can import their old values once via:

    FEATURES_GUILD_ID=<guild that owns the global no-prefix role/log>
    NO_PREFIX_ROLE_ID=<role id>
    NO_PREFIX_LOG_CHANNEL_ID=<channel id>
    BUG_REPORT_CHANNEL_ID=<channel id>
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from typing import Iterator, NamedTuple

BOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BOT_DIR, "db", "feature_config.db")
TABLE = "guild_features"


class FeatureConfig(NamedTuple):
    guild_id: int
    no_prefix_role_id: int | None
    no_prefix_log_channel_id: int | None
    bug_report_channel_id: int | None


def _env_int(name: str) -> int | None:
    raw = (os.getenv(name) or "").strip()
    return int(raw) if raw.isdigit() else None


def ensure_table() -> None:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {TABLE} (
                guild_id INTEGER PRIMARY KEY,
                no_prefix_role_id INTEGER,
                no_prefix_log_channel_id INTEGER,
                bug_report_channel_id INTEGER
            )
            """
        )
        guild = _env_int("FEATURES_GUILD_ID")
        legacy = (
            _env_int("NO_PREFIX_ROLE_ID"),
            _env_int("NO_PREFIX_LOG_CHANNEL_ID"),
            _env_int("BUG_REPORT_CHANNEL_ID"),
        )
        if guild and any(v is not None for v in legacy):
            conn.execute(
                f"""INSERT OR IGNORE INTO {TABLE}
                    (guild_id, no_prefix_role_id, no_prefix_log_channel_id,
                     bug_report_channel_id) VALUES (?, ?, ?, ?)""",
                (guild, *legacy),
            )
        conn.commit()


def get(guild_id: int) -> FeatureConfig | None:
    ensure_table()
    with closing(sqlite3.connect(DB_PATH)) as conn:
        row = conn.execute(
            f"""SELECT guild_id, no_prefix_role_id, no_prefix_log_channel_id,
                       bug_report_channel_id
                FROM {TABLE} WHERE guild_id = ?""",
            (guild_id,),
        ).fetchone()
    return FeatureConfig(*row) if row else None


def iter_configured() -> Iterator[FeatureConfig]:
    ensure_table()
    with closing(sqlite3.connect(DB_PATH)) as conn:
        rows = conn.execute(
            f"""SELECT guild_id, no_prefix_role_id, no_prefix_log_channel_id,
                       bug_report_channel_id
                FROM {TABLE}
                WHERE COALESCE(no_prefix_role_id, no_prefix_log_channel_id,
                               bug_report_channel_id) IS NOT NULL
                ORDER BY guild_id"""
        ).fetchall()
    for row in rows:
        yield FeatureConfig(*row)


def set_features(
    guild_id: int,
    *,
    no_prefix_role_id: int | None = None,
    no_prefix_log_channel_id: int | None = None,
    bug_report_channel_id: int | None = None,
) -> None:
    ensure_table()
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute(
            f"""
            INSERT INTO {TABLE}
                (guild_id, no_prefix_role_id, no_prefix_log_channel_id,
                 bug_report_channel_id)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
                no_prefix_role_id=excluded.no_prefix_role_id,
                no_prefix_log_channel_id=excluded.no_prefix_log_channel_id,
                bug_report_channel_id=excluded.bug_report_channel_id
            """,
            (guild_id, no_prefix_role_id, no_prefix_log_channel_id, bug_report_channel_id),
        )
        conn.commit()
