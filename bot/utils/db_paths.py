"""Canonical on-disk locations for the bot's SQLite databases.

Both the cogs and the dashboard API must agree on which file a database name
refers to.  Historically some callers used ``<BOT_DIR>/<name>.db`` while others
used ``<BOT_DIR>/db/<name>.db``; this helper is the single source of truth.
"""

import os

BOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resolve_db_path(filename: str) -> str:
    """Return the canonical path for ``filename`` (a DB basename).

    Preference order:
      1. an existing ``<BOT_DIR>/db/<filename>`` (the current storage location);
      2. an existing legacy ``<BOT_DIR>/<filename>`` (kept working unchanged);
      3. ``<BOT_DIR>/db/<filename>`` when the db directory exists, so a new
         database is created alongside the others;
      4. the legacy root path when there is no db directory yet.
    """
    db_dir = os.path.join(BOT_DIR, "db")
    db_path = os.path.join(db_dir, filename)
    legacy_path = os.path.join(BOT_DIR, filename)

    if os.path.isfile(db_path):
        return db_path
    if os.path.isfile(legacy_path):
        return legacy_path
    return db_path if os.path.isdir(db_dir) else legacy_path
