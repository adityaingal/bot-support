# ╔══════════════════════════════════════════════════════════════════╗
# ║                                                                  ║
# ║   ░█▀▀░█▀█░█▀▄░█▀▀░█░█   ░█▀▄░█▀▀░█░█░█▀▀                     ║
# ║   ░█░░░█░█░█░█░█▀▀░▄▀▄   ░█░█░█▀▀░▀▄▀░▀▀█                     ║
# ║   ░▀▀▀░▀▀▀░▀▀░░▀▀▀░▀░▀   ░▀▀░░▀▀▀░░▀░░▀▀▀                     ║
# ║                                                                  ║
# ║            © 2026 OGADI — All Rights Reserved                    ║
# ║                                                                  ║
# ║   discord  ──  https://discord.gg/UVRWygSpJq                    ║
# ║                                                                  ║
# ╚══════════════════════════════════════════════════════════════════╝

"""
Automatic per-guild setup — fully silent, no commands required.

Fills ONLY missing configuration for every guild the bot is in (existing
guilds at startup + newly joined ones):

- prefix     -> ">"                          (db/prefix.db)
- antinuke   -> enabled                      (db/anti.db)
- welcome    -> simple message               (db/welcome.db)
- tickets    -> config + 1 category + panel  (db/ticket.db)
- logging    -> all categories to a channel  (jsondb/logging_config.json)

Existing settings are NEVER overwritten — safe to run repeatedly.
autorole/goodbye have no sensible default (no role to grant / no goodbye
feature exists) and are intentionally left untouched.
"""

from __future__ import annotations

import json
import os
import sqlite3
import asyncio
from datetime import datetime
from typing import Any, Callable, Optional

import discord

BOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULT_PREFIX = ">"
WELCOME_MESSAGE = "Welcome {user} to {server_name}! Glad you're here."
TICKET_PANEL_TITLE = "Support Tickets"
TICKET_PANEL_DESC = "Click a button below to create a ticket."
TICKET_PANEL_COLOR = 0x2ECC71

LOG_CATEGORIES = [
    "message_events",
    "join_leave_events",
    "member_moderation",
    "voice_events",
    "channel_events",
    "role_events",
    "emoji_events",
    "reaction_events",
    "system_events",
]

def _log_config_path() -> str:
    return os.path.join(BOT_DIR, "jsondb", "logging_config.json")


def _emit(msg: str) -> None:
    try:
        print(f"INFO  - [AutoSetup] {msg}", flush=True)
    except Exception:
        pass


def _warn(msg: str) -> None:
    try:
        print(f"WARNING - [AutoSetup] {msg}", flush=True)
    except Exception:
        pass


def pick_channel(guild: discord.Guild) -> Optional[discord.TextChannel]:
    """Best channel for automated posts: system channel, then #general,
    then the first text channel where the bot can send messages."""
    me = guild.me
    sc = guild.system_channel
    if sc is not None and sc.permissions_for(me).send_messages:
        return sc
    general = discord.utils.get(guild.text_channels, name="general")
    if general is not None and general.permissions_for(me).send_messages:
        return general
    for ch in guild.text_channels:
        try:
            if ch.permissions_for(me).send_messages:
                return ch
        except Exception:
            continue
    return None


def _with_db(path: str, op: Callable[[sqlite3.Connection], Any]) -> Any:
    full = path if os.path.isabs(path) else os.path.join(BOT_DIR, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    conn = sqlite3.connect(full, timeout=10)
    try:
        conn.execute("PRAGMA busy_timeout = 5000")
        result = op(conn)
        conn.commit()
        return result
    finally:
        conn.close()


async def setup_guild_defaults(bot: discord.Client, guild: discord.Guild) -> dict[str, str]:
    """Idempotently fill missing per-guild defaults. Returns per-feature status."""
    results: dict[str, str] = {}
    gid = guild.id

    # ── 1. Prefix (default ">") ───────────────────────────────────────
    try:
        def _prefix_op(conn: sqlite3.Connection):
            conn.execute(
                "CREATE TABLE IF NOT EXISTS prefixes "
                "(guild_id INTEGER PRIMARY KEY, prefix TEXT NOT NULL)"
            )
            cur = conn.execute(
                "SELECT prefix FROM prefixes WHERE guild_id = ?", (gid,)
            )
            if cur.fetchone() is None:
                conn.execute(
                    "INSERT INTO prefixes (guild_id, prefix) VALUES (?, ?)",
                    (gid, DEFAULT_PREFIX),
                )
                return "set"
            return "kept"
        results["prefix"] = await asyncio.to_thread(_with_db, "db/prefix.db", _prefix_op)
    except Exception as e:
        results["prefix"] = f"error: {type(e).__name__}"
        _warn(f"{guild.name}: prefix default failed: {e!r}")

    # ── 2. Antinuke (enable protection) ───────────────────────────────
    try:
        def _antinuke_op(conn: sqlite3.Connection):
            conn.execute(
                "CREATE TABLE IF NOT EXISTS antinuke "
                "(guild_id INTEGER PRIMARY KEY, status BOOLEAN)"
            )
            cur = conn.execute(
                "SELECT status FROM antinuke WHERE guild_id = ?", (gid,)
            )
            row = cur.fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO antinuke (guild_id, status) VALUES (?, ?)",
                    (gid, 1),
                )
                return "enabled"
            if not row[0]:
                return "kept (disabled by user)"
            return "kept"
        results["antinuke"] = await asyncio.to_thread(_with_db, "db/anti.db", _antinuke_op)
    except Exception as e:
        results["antinuke"] = f"error: {type(e).__name__}"
        _warn(f"{guild.name}: antinuke default failed: {e!r}")

    # ── 3. Welcome message ────────────────────────────────────────────
    try:
        channel = pick_channel(guild)
        if channel is None:
            results["welcome"] = "skipped (no writable channel)"
        else:
            def _welcome_op(conn: sqlite3.Connection):
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS welcome ("
                    "guild_id INTEGER PRIMARY KEY, welcome_type TEXT, "
                    "welcome_message TEXT, channel_id INTEGER, "
                    "embed_data TEXT, auto_delete_duration INTEGER)"
                )
                cur = conn.execute(
                    "SELECT guild_id FROM welcome WHERE guild_id = ?", (gid,)
                )
                if cur.fetchone() is not None:
                    return "kept"
                conn.execute(
                    "INSERT INTO welcome "
                    "(guild_id, welcome_type, welcome_message, channel_id, "
                    " embed_data, auto_delete_duration) "
                    "VALUES (?, 'simple', ?, ?, NULL, NULL)",
                    (gid, WELCOME_MESSAGE, channel.id),
                )
                return "set"
            results["welcome"] = await asyncio.to_thread(_with_db, "db/welcome.db", _welcome_op)
    except Exception as e:
        results["welcome"] = f"error: {type(e).__name__}"
        _warn(f"{guild.name}: welcome default failed: {e!r}")

    # ── 4. Tickets (config + one category + panel) ────────────────────
    try:
        channel = pick_channel(guild)
        if channel is None:
            results["tickets"] = "skipped (no writable channel)"
        else:
            def _ticket_op(conn: sqlite3.Connection):
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS guild_configs ("
                    "guild_id INTEGER PRIMARY KEY, panel_channel_id INTEGER, "
                    "logging_channel_id INTEGER, panel_message_id INTEGER, "
                    "panel_type TEXT, embed_title TEXT, embed_description TEXT, "
                    "embed_color INTEGER, embed_image_url TEXT, "
                    "embed_thumbnail_url TEXT, closed_category_id INTEGER)"
                )
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS ticket_categories ("
                    "category_id INTEGER PRIMARY KEY AUTOINCREMENT, "
                    "guild_id INTEGER, name TEXT NOT NULL, emoji TEXT, "
                    "notified_roles TEXT, button_style INTEGER, "
                    "discord_category_id INTEGER)"
                )
                cur = conn.execute(
                    "SELECT guild_id FROM guild_configs WHERE guild_id = ?", (gid,)
                )
                if cur.fetchone() is None:
                    conn.execute(
                        "INSERT INTO guild_configs "
                        "(guild_id, panel_channel_id, panel_type, embed_title, "
                        " embed_description, embed_color) "
                        "VALUES (?, ?, 'button', ?, ?, ?)",
                        (gid, channel.id, TICKET_PANEL_TITLE,
                         TICKET_PANEL_DESC, TICKET_PANEL_COLOR),
                    )
                    return "config-set"

                cur = conn.execute(
                    "SELECT COUNT(*) FROM ticket_categories WHERE guild_id = ?", (gid,)
                )
                if cur.fetchone()[0] > 0:
                    return "kept"
                return "needs-category"
            state = await asyncio.to_thread(_with_db, "db/ticket.db", _ticket_op)

            if state == "needs-category" or state == "config-set":
                category: Optional[discord.CategoryChannel] = None
                try:
                    overwrites = {
                        guild.default_role: discord.PermissionOverwrite(view_channel=False)
                    }
                    category = await guild.create_category(
                        "General Support Tickets", overwrites=overwrites
                    )
                except Exception:
                    category = None

                if category is not None:
                    def _cat_op(conn: sqlite3.Connection):
                        conn.execute(
                            "INSERT INTO ticket_categories "
                            "(guild_id, name, emoji, notified_roles, button_style, "
                            " discord_category_id) VALUES (?, ?, ?, ?, ?, ?)",
                            (gid, "General Support", "🎫", None, 2, category.id),
                        )
                    await asyncio.to_thread(_with_db, "db/ticket.db", _cat_op)

                    # Post the panel using the ticket cog's own view builder.
                    cog = bot.get_cog("Ticket System")
                    view = None
                    try:
                        view = cog.create_panel_view(gid) if cog else None
                    except Exception:
                        view = None
                    embed = discord.Embed(
                        title=TICKET_PANEL_TITLE,
                        description=TICKET_PANEL_DESC,
                        color=TICKET_PANEL_COLOR,
                    )
                    try:
                        if view is not None:
                            msg = await channel.send(embed=embed, view=view)
                        else:
                            msg = await channel.send(embed=embed)

                        def _panel_op(conn: sqlite3.Connection):
                            conn.execute(
                                "UPDATE guild_configs SET panel_message_id = ? "
                                "WHERE guild_id = ?",
                                (msg.id, gid),
                            )
                        await asyncio.to_thread(_with_db, "db/ticket.db", _panel_op)
                        results["tickets"] = "panel-posted"
                    except Exception:
                        results["tickets"] = "category-set (panel failed)"
                else:
                    results["tickets"] = "config-set (no category perms)"
            else:
                results["tickets"] = state
    except Exception as e:
        results["tickets"] = f"error: {type(e).__name__}"
        _warn(f"{guild.name}: ticket default failed: {e!r}")

    # ── 5. Logging (all categories -> chosen channel) ─────────────────
    try:
        channel = pick_channel(guild)
        if channel is None:
            results["logging"] = "skipped (no writable channel)"
        else:
            def _log_op(_conn=None):
                os.makedirs(os.path.dirname(_log_config_path()), exist_ok=True)
                data: dict[str, Any] = {}
                if os.path.exists(_log_config_path()):
                    try:
                        with open(_log_config_path(), "r", encoding="utf-8") as f:
                            data = json.load(f)
                    except Exception:
                        data = {}
                key = str(gid)
                if key in data:
                    return "kept", None
                entry = {
                    "guild_id": key,
                    "log_channels": {cat: channel.id for cat in LOG_CATEGORIES},
                    "log_enabled": {cat: True for cat in LOG_CATEGORIES},
                    "ignore_channels": [],
                    "ignore_roles": [],
                    "ignore_users": [],
                    "auto_delete_duration": None,
                    "last_updated": datetime.utcnow().isoformat(),
                }
                data[key] = entry
                tmp = _log_config_path() + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2)
                os.replace(tmp, _log_config_path())
                return "set", entry
            log_state, log_entry = await asyncio.to_thread(_log_op)

            if log_state == "set" and log_entry is not None:
                # The logging cog reads from its own cache — mirror the entry.
                cog = bot.get_cog("Logging")
                if cog is not None:
                    try:
                        cog.config_cache[gid] = log_entry
                    except Exception:
                        pass
            results["logging"] = log_state
    except Exception as e:
        results["logging"] = f"error: {type(e).__name__}"
        _warn(f"{guild.name}: logging default failed: {e!r}")

    return results


async def auto_setup_all(bot: discord.Client) -> None:
    """Apply defaults to every guild the bot is already in (startup)."""
    await asyncio.sleep(20)  # let cogs finish their own initialization
    guilds = list(getattr(bot, "guilds", []) or [])
    _emit(f"Applying automatic defaults to {len(guilds)} server(s)...")
    for guild in guilds:
        try:
            res = await setup_guild_defaults(bot, guild)
            _emit(f"{guild.name}: {res}")
        except Exception as e:
            _warn(f"{guild.name}: auto-setup failed: {e!r}")
