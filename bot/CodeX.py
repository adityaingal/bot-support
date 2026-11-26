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

import os
import sys
import signal
import subprocess
# os.system("")
import asyncio
import traceback
from threading import Thread
from datetime import datetime
import random
import socket
import time

from utils.logging_setup import configure_console_logging, get_logger

# Logging must never be able to crash the process. Render logs are UTF-8, but
# a redirected/CI stdout can fall back to a legacy codec that cannot encode the
# symbols used in the log messages below.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


# --- Structured console logging (Render captures stdout/stderr) ---
# All internal diagnostics are console-only.  Nothing here may send a
# message to Discord.  Configure after dotenv so SUPPORT_LOG_LEVEL works.
from dotenv import load_dotenv

load_dotenv()
_LOG = configure_console_logging()
log_info = _LOG.info
log_warning = _LOG.warning
log_error = _LOG.error


# --- Environment + TOKEN validation (fail fast, before anything else starts) ---
log_info("Starting Support...")

if not (os.getenv("TOKEN") or "").strip():
    log_error("TOKEN environment variable is missing.")
    log_error("Configure TOKEN in Render Environment Variables.")
    log_error("Support failed to start. Reason: no Discord bot token configured.")
    raise SystemExit(1)


def _setup_persistent_db() -> None:
    """On Render, redirect the relative db/ directory onto a persistent Disk.

    Every cog opens its SQLite files via a relative path like ``db/anti.db``.
    Render's filesystem is ephemeral: anything written under the checkout is
    wiped on each deploy/restart (and on free-tier wake-from-sleep). When a
    Render Disk is mounted, setting RENDER_DISK_PATH to its mount point makes
    this swap the local ``db`` folder for a symlink onto the disk, so all 36
    SQLite files survive redeploys. No-op when RENDER_DISK_PATH is unset
    (local dev, or a plan without disks).
    """
    disk = (os.getenv("RENDER_DISK_PATH") or "").strip()
    if not disk:
        return
    import shutil

    target = os.path.join(disk, "db")
    local = os.path.join(os.getcwd(), "db")
    try:
        os.makedirs(target, exist_ok=True)
    except Exception as e:
        log_warning(f"Persistent db: could not create {target}: {e!r}")
        return

    # Already linked to the disk?
    try:
        if os.path.islink(local) and os.path.realpath(local) == os.path.realpath(target):
            return
    except OSError:
        pass

    # First boot: seed the disk from any files already in the checkout.
    try:
        if os.path.isdir(local) and not os.path.islink(local):
            for name in os.listdir(local):
                src = os.path.join(local, name)
                dst = os.path.join(target, name)
                if os.path.isfile(src) and not os.path.exists(dst):
                    shutil.copy2(src, dst)
    except Exception as e:
        log_warning(f"Persistent db: seed failed: {e!r}")

    # Swap the ephemeral folder for a symlink onto the disk. Renames the
    # original aside first and restores it if the symlink fails (e.g. Windows
    # without Developer Mode), so a failed swap never loses the db/ folder.
    bak = local + ".__persist_bak"
    try:
        if os.path.isdir(local) and not os.path.islink(local):
            if os.path.exists(bak):
                shutil.rmtree(bak, ignore_errors=True)
            os.rename(local, bak)
        elif os.path.exists(local) and not os.path.islink(local):
            os.remove(local)
        os.symlink(target, local, target_is_directory=True)
    except Exception as e:
        # Roll the original folder back into place.
        try:
            if not os.path.exists(local) and os.path.isdir(bak):
                os.rename(bak, local)
        except OSError:
            pass
        log_warning(f"Persistent db: could not link {local} -> {target}: {e!r}")
        return

    # Success: drop the backup copy.
    try:
        if os.path.isdir(bak):
            shutil.rmtree(bak, ignore_errors=True)
    except OSError:
        pass
    log_info(f"Persistent db enabled -> {target}")


_setup_persistent_db()


def _enforce_python_version() -> None:
    """Refuse to start on untested Python versions (Render may default newest).

    discord.py 2.7.1 + aiohttp are verified on 3.11–3.13. On 3.14+ the Discord
    login fails deterministically with ``RuntimeError: Session is closed`` on
    every attempt, and retrying only earns a Cloudflare rate-limit. Fail fast
    with an actionable message instead.
    """
    v = sys.version_info
    if v >= (3, 14):
        log_error(
            f"Unsupported Python {v.major}.{v.minor}.{v.micro}. discord.py 2.7.1 + aiohttp "
            "fail login with 'Session is closed' on Python 3.14+. "
            "Set the PYTHON_VERSION env var to 3.11 and redeploy."
        )
        raise SystemExit(1)


_enforce_python_version()

log_info("Loading configuration...")

import aiohttp
import aiosqlite
import weakref
import discord
try:
    from discord import Spotify
except ImportError:
    try:
        from discord.activity import Spotify
    except ImportError:
        Spotify = getattr(discord, "Spotify", None)
from discord.ext import commands, tasks
from discord.utils import MISSING

# aiosqlite runs every query on a dedicated *non-daemon* thread that only
# stops when the connection is closed. Any connection left open (cogs, API
# routes) would keep the interpreter alive after shutdown, so every connection
# opened by this process is tracked here and closed during shutdown.
# A WeakSet keeps connections that are closed and released from piling up.
_aiosqlite_connections: weakref.WeakSet = weakref.WeakSet()
_aiosqlite_connect = aiosqlite.connect


def _tracked_aiosqlite_connect(*args, **kwargs):
    # aiosqlite.connect() returns the connection proxy synchronously (it can be
    # awaited or used with `async with`), so this wrapper must stay synchronous
    # and return that same object.
    connection = _aiosqlite_connect(*args, **kwargs)
    try:
        _aiosqlite_connections.add(connection)
    except TypeError:
        pass
    return connection


aiosqlite.connect = _tracked_aiosqlite_connect

from core import Context
from core.Cog import Cog
from core.zyrox import zyrox, ExtensionLoadError
from utils.Tools import *
from utils.config import *
from utils.emoji import SUCCESS, ERROR, TICK, CROSS, REACTION_TEST_EMOJIS
from utils.sync_emojis import run_sync
from utils import keepalive
from utils import db_backup
from utils import auto_setup
from utils import stats_config
from utils import guild_features
from utils.http import http_client, describe_http_failure, log_discord_once
from utils import cloudbreaker
from utils import dbhealth
from utils.cloudbreaker import CloudflareBanError

cloudbreaker.install()

# Reuse a small set of persistent aiosqlite connections instead of spawning a
# new worker thread + file open for every query. Each message used to open
# ~40-60 connections (get_prefix, automod listeners, blacklist checks, ...),
# which dominated response latency. Installed AFTER the tracking patch above so
# pooled connections are still registered and closed during shutdown. The
# `utils.dbpool` import is deferred until after core/utils are loaded to avoid
# a circular import during package bootstrap.
from utils.dbpool import install as _install_dbpool

_install_dbpool(aiosqlite)

import cogs


# jishaku is no longer imported here: it is loaded from setup_hook (see
# core.zyrox) as a background task so its ~440ms import overlaps the gateway
# connect instead of delaying it.
os.environ["JISHAKU_NO_DM_TRACEBACK"] = "False"
os.environ["JISHAKU_HIDE"] = "True"
os.environ["JISHAKU_NO_UNDERSCORE"] = "True"
os.environ["JISHAKU_FORCE_PAGINATOR"] = "True"

# Always prefer the value handed out by the process environment (Render) and
# never allow a committed file to silently provide a token.
TOKEN = (os.getenv("TOKEN") or "").strip()

# Optional exit IP for all Discord traffic (REST login, gateway, CDN) — read by
# core.zyrox too. Render's shared PDX IPs are frequently Cloudflare-blocked, so
# a proxy is the only way to get a *different* exit IP and skip a multi-hour
# Retry-After wait. Also gates the IPv6 escape hatch below: swapping address
# family keeps the same exit IP (so it cannot lift a block) and would only make
# the proxy connection itself fail.
DISCORD_PROXY = (os.getenv("DISCORD_PROXY") or "").strip() or None

log_info("Loading configuration... done")

# --- Configuration ---
# Statistics/log channels are configured per guild via `/statsconfig set`
# (see utils/stats_config.py).  The old global hardcoded IDs were removed:
# they silently no-op in every other guild and leaked one operator's layout
# into the source tree.

# Bounded startup retries for *recoverable* failures only (network/DNS/rate
# limit). Fatal errors (bad token, missing intents, failed cog load) exit
# immediately so the problem stays visible instead of being retried forever.
MAX_START_ATTEMPTS = 7
# A 429/Cloudflare block during login honours the FULL server cooldown:
# we sleep until Retry-After expires (monotonic clock), then make ONE
# controlled recovery attempt. Mid-ban polling renews the Cloudflare
# block (the production bug: logs showed "cooldown 60s" while the server
# said Retry-After=3076). We never exit the process: a Render restart
# resets everything and restart loops are what historically kept renewing
# blocks.
MAX_RATE_LIMIT_WAITS = 30
RATE_LIMIT_BASE_WAIT = 120.0
RATE_LIMIT_MAX_WAIT = 1800.0
# Legacy poll-interval constant: no longer used to clamp 429 waits
# (full-cooldown sleep replaced polling). Kept for compatibility.
RATE_LIMIT_POLL_MAX = 60.0
# Ceiling for honouring a 429's Retry-After. Observed blocks on Render's
# shared egress IPs: 7.2h, 15.4h (Retry-After=55333) and ~23h
# (discord-api-docs issue #8570 - same Render 429-after-idle pattern).
RATE_LIMIT_RETRY_AFTER_CAP = 172800.0
SHUTDOWN_TIMEOUT = 20  # seconds to wait for a running shutdown before moving on

# Live startup state, published on /api/status (one HTTP GET beats digging
# through Render logs while the bot is not yet online).
startup_state = {"phase": "init", "attempt": 0, "last_error": None, "next_retry_in": None}

# Render Singapore has no IPv6 route — cache the negative result so the
# escape-hatch probe runs once per process instead of on every retry.
_ipv6_unavailable = False


def _set_startup(**kwargs) -> None:
    try:
        startup_state.update(kwargs)
        startup_state["updated"] = datetime.utcnow().isoformat(timespec="seconds") + "Z"
    except Exception:
        pass


def _rate_limit_headers(exc) -> dict:
    """Readable subset of a 429's response headers (never the body).

    Retry-After says exactly how long the block lasts; Via/CF-RAY tell a
    Cloudflare edge block apart from a normal Discord bucket limit.
    """
    headers = getattr(getattr(exc, "response", None), "headers", None)
    if headers is None:
        return {}
    out = {}
    for key in ("Retry-After", "Via", "CF-RAY", "CF-Cache-Status"):
        value = headers.get(key)
        if value:
            out[key] = value
    return out


async def _discord_blocked_over(family: int) -> bool:
    """True when discord.com cannot be usefully reached with this address family.

    Escape hatch for edge blocks: if the default (IPv4) route is blocked but
    IPv6 still answers normally, login can be forced over IPv6.

    When DISCORD_PROXY is set the probe goes through it too, so the verdict
    describes the IP Discord actually sees instead of Render's blocked one.
    """
    label = "IPv6" if family == socket.AF_INET6 else "IPv4"
    try:
        conn = aiohttp.TCPConnector(family=family, limit=1)
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(connector=conn, timeout=timeout) as probe:
            async with probe.get(
                "https://discord.com/api/v10/users/@me",
                headers={"User-Agent": "DiscordBot (https://discord.com, 2.0) Python/3.11 aiohttp/3.9"},
                proxy=DISCORD_PROXY,
            ) as resp:
                text = await resp.text()
                blocked = resp.status == 429 or "<html" in text.lower()
                log_info(f"[netcheck] discord.com over {label}: HTTP {resp.status} "
                         f"({'BLOCKED' if blocked else 'ok'})")
                return blocked
    except Exception as e:
        log_warning(f"[netcheck] discord.com over {label} unreachable: {type(e).__name__}: {e}")
        # No route / no DNS for this family (Render Singapore has no IPv6):
        # remember so the escape-hatch probe stops running every retry.
        if family == socket.AF_INET6:
            globals()["_ipv6_unavailable"] = True
        return True


client = zyrox()
tree = client.tree

# --- One-shot startup guards -------------------------------------------------
# Discord fires on_ready again after every gateway reconnect, so every startup
# side effect below must run exactly once per process (no duplicate tasks).
_ready_done = False
_stats_task = None
_sync_task = None
_emoji_task = None


# --- Per-guild statistics configuration ------------------------------------
# Replaces the removed global channel-ID constants. All output stays in the
# invoking channel; no automatic announcements are sent anywhere.
@client.hybrid_group(
    name="statsconfig",
    help="Configure this guild's server/user count channels.",
)
@commands.has_permissions(administrator=True)
@commands.guild_only()
async def statsconfig(ctx: commands.Context):
    if ctx.invoked_subcommand is None:
        cfg = stats_config.get(ctx.guild.id)
        summary = (
            f"Server count: {f'<#{cfg.server_count_channel_id}>' if cfg and cfg.server_count_channel_id else 'not set'}\n"
            f"User count: {f'<#{cfg.user_count_channel_id}>' if cfg and cfg.user_count_channel_id else 'not set'}\n"
            f"Join/leave log: {f'<#{cfg.log_channel_id}>' if cfg and cfg.log_channel_id else 'not set'}"
        )
        embed = discord.Embed(
            title="Statistics configuration", description=summary, color=0x5865F2
        )
        await ctx.send(embed=embed)


@statsconfig.command(name="set", help="Set or clear the configured channels.")
async def statsconfig_set(
    ctx: commands.Context,
    server_channel: discord.TextChannel | None = None,
    user_channel: discord.TextChannel | None = None,
    log_channel: discord.TextChannel | None = None,
):
    stats_config.set_channels(
        ctx.guild.id,
        server_count_channel_id=server_channel.id if server_channel else None,
        user_count_channel_id=user_channel.id if user_channel else None,
        log_channel_id=log_channel.id if log_channel else None,
    )
    log_info(f"Stats channels updated for guild {ctx.guild.id}")
    embed = discord.Embed(
        description=(
            "Statistics channels saved. Omitted channels were cleared. "
            "Use `/statsconfig` to view the current values."
        ),
        color=0x57F287,
    )
    await ctx.send(embed=embed)


# --- Per-guild feature channels/roles ---------------------------------------
@client.hybrid_group(
    name="featuresconfig",
    help="Configure this guild's no-prefix and bug-report destinations.",
)
@commands.has_permissions(administrator=True)
@commands.guild_only()
async def featuresconfig(ctx: commands.Context):
    if ctx.invoked_subcommand is None:
        cfg = guild_features.get(ctx.guild.id)
        summary = (
            f"No-prefix role: {f'<@&{cfg.no_prefix_role_id}>' if cfg and cfg.no_prefix_role_id else 'not set'}\n"
            f"No-prefix log: {f'<#{cfg.no_prefix_log_channel_id}>' if cfg and cfg.no_prefix_log_channel_id else 'not set'}\n"
            f"Bug reports: {f'<#{cfg.bug_report_channel_id}>' if cfg and cfg.bug_report_channel_id else 'not set'}"
        )
        await ctx.send(embed=discord.Embed(
            title="Feature configuration", description=summary, color=0x5865F2
        ))


@featuresconfig.command(name="set", help="Set or clear feature destinations.")
async def featuresconfig_set(
    ctx: commands.Context,
    no_prefix_role: discord.Role | None = None,
    no_prefix_log: discord.TextChannel | None = None,
    bug_reports: discord.TextChannel | None = None,
):
    guild_features.set_features(
        ctx.guild.id,
        no_prefix_role_id=no_prefix_role.id if no_prefix_role else None,
        no_prefix_log_channel_id=no_prefix_log.id if no_prefix_log else None,
        bug_report_channel_id=bug_reports.id if bug_reports else None,
    )
    log_info(f"Feature channels updated for guild {ctx.guild.id}")
    await ctx.send(embed=discord.Embed(
        description=(
            "Feature destinations saved. Omitted values were cleared. "
            "Use `/featuresconfig` to view them."
        ),
        color=0x57F287,
    ))


# --- Background Task for Stats ---
async def update_stats():
    """Update channel names configured per guild. Console-only diagnostics."""
    await client.wait_until_ready()
    while not client.is_closed():
        try:
            servers = len(client.guilds)
            users = sum(
                guild.member_count for guild in client.guilds if guild.member_count is not None
            )

            for cfg in stats_config.iter_configured():
                targets = (
                    (cfg.server_count_channel_id, f"Servers: {servers}"),
                    (cfg.user_count_channel_id, f"Users: {users}"),
                )
                for channel_id, desired_name in targets:
                    if channel_id is None:
                        continue
                    channel = client.get_channel(channel_id)
                    if channel is None:
                        log_warning(
                            f"Stats channel {channel_id} for guild {cfg.guild_id} is not visible"
                        )
                        continue
                    if channel.name == desired_name:
                        continue
                    try:
                        await channel.edit(name=desired_name)
                        log_info(
                            f"Updated stats channel {channel_id} in guild {cfg.guild_id}"
                        )
                    except discord.Forbidden:
                        log_warning(
                            f"Cannot edit stats channel {channel_id} in guild {cfg.guild_id}"
                        )
        except Exception as e:
            log_warning(f"Stats update skipped: {e!r}")

        await asyncio.sleep(1800)  # Update every 30 minutes


def _command_tree_hash() -> str:
    """Stable hash of every command/group signature in the tree.

    Used to skip the full PUT /commands sync when nothing changed since
    the last successful sync (saves a large REST call on every restart).
    """
    import hashlib

    def _walk(cmds):
        rows = []
        for c in cmds:
            params = []
            for p in getattr(c, "parameters", []) or []:
                try:
                    params.append(f"{p.name}:{getattr(getattr(p.type, 'name', None), 'name', p.type)}")
                except Exception:
                    params.append(getattr(p, "name", "?"))
            rows.append(f"{c.name}|{getattr(c, 'description', '') or ''}|{','.join(params)}")
            if hasattr(c, "commands"):
                rows.extend(_walk(c.commands))
        return rows

    blob = "\n".join(sorted(_walk(client.tree.get_commands())))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


_SYNC_HASH_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "db", ".cmd_tree_hash")


async def sync_commands():
    """Sync the application command tree (once per process, and only when
    the command definitions changed since the last successful sync)."""
    try:
        if os.getenv("DISCORD_SYNC_ON_START", "true").strip().lower() != "true":
            log_info("[DISCORD] Command tree sync disabled via DISCORD_SYNC_ON_START")
            return
        new_hash = _command_tree_hash()
        try:
            if os.path.exists(_SYNC_HASH_FILE):
                with open(_SYNC_HASH_FILE, "r", encoding="utf-8") as f:
                    if f.read().strip() == new_hash:
                        log_info("[DISCORD] Command tree unchanged - sync skipped")
                        return
        except Exception:
            pass
        synced = await client.tree.sync()
        all_commands = list(client.commands)
        try:
            with open(_SYNC_HASH_FILE, "w", encoding="utf-8") as f:
                f.write(new_hash)
        except Exception:
            pass
        log_info(f"Synced {len(all_commands)} prefix commands and {len(synced)} slash commands")
    except Exception as e:
        # A failed sync must not block anything else; the hash is NOT
        # updated so the next start retries.
        log_warning(f"Command tree sync failed: {e!r}")


# --- Event Handlers ---
@client.event
async def on_connect():
    log_info("Discord connected")


@client.event
async def on_disconnect():
    log_warning("Discord gateway disconnected; waiting for automatic reconnect...")


@client.event
async def on_resumed():
    log_info("Discord session resumed successfully.")


@client.event
async def on_error(event_method, *args, **kwargs):
    # Never let an exception inside one event handler take the bot down;
    # technical details stay in the Render logs, never in Discord.
    exc_type, exc, tb = sys.exc_info()
    log_error(f"Unhandled event exception in {event_method}: {exc!r}")
    if tb is not None:
        traceback.print_exception(exc_type, exc, tb)


@client.event
async def on_ready():
    global _ready_done, _stats_task, _sync_task, _emoji_task

    if _ready_done:
        # Reconnect: the gateway is back, nothing to restart.
        log_info("Discord session resumed; bot is ready again.")
        return
    _ready_done = True

    # Safety net: wrap every check registered so far (including cogs and
    # extensions loaded after setup_hook) so developers in OWNER_IDS can
    # run any command in any guild. Idempotent — add_command already
    # covers commands one by one.
    try:
        from utils.owner_bypass import install_owner_bypass
        wrapped = install_owner_bypass(client)
        if wrapped:
            log_info(f"Owner bypass installed for {wrapped} command check(s)")
    except Exception as e:
        log_warning(f"Owner bypass install failed: {e!r}")

    try:
        stats_config.ensure_table()
    except Exception as e:
        log_warning(f"Stats configuration table unavailable: {e!r}")

    log_info("Bot started successfully")
    log_info("Discord connection established.")
    log_info(f"Logged in as: {client.user}")
    log_info(f"Connected to {len(client.guilds)} guilds")
    log_info(f"Connected to {len(client.users)} users")
    _set_startup(phase="ready", last_error=None, next_retry_in=None, attempt=0)
    try:
        cloudbreaker.report_connected()
    except Exception:
        pass

    # If a mid-session 429 trips the breaker, only the exempt users/@me probe
    # can clear it — start it now. The probe sleeps out the FULL cooldown
    # (no mid-ban polls) and makes one controlled attempt at expiry.
    try:
        cloudbreaker.start_probe(TOKEN)
    except Exception as e:
        log_warning(f"cloudbreaker probe start failed: {e!r}")

    # Staggered task startup (post-recovery burst control): core sync first,
    # optional work later — never resume everything at once after a ban.
    # Emoji sync runs as its own task: it makes several Discord API round
    # trips (and sleeps 0.5s between writes), so awaiting it here delayed
    # slash-command sync, stats and the DB backup task by that whole window.
    async def _emoji_sync_worker():
        try:
            await asyncio.sleep(120)  # priority 4: well after core tasks
            await run_sync(TOKEN)
        except Exception as e:
            log_warning(f"Emoji sync skipped/failed: {e!r}")

    _emoji_task = asyncio.create_task(_emoji_sync_worker(), name="support:emoji_sync")
    _sync_task = asyncio.create_task(sync_commands(), name="support:sync_commands")
    _stats_task = asyncio.create_task(update_stats(), name="support:update_stats")
    try:
        db_backup.start(client)  # own task; initial delay of 120s built in
    except Exception as e:
        log_warning(f"Database backup task start failed: {e!r}")
    # Automatic per-guild defaults for every existing server (idempotent).
    try:
        asyncio.create_task(auto_setup.auto_setup_all(client), name="support:auto_setup")
    except Exception as e:
        log_warning(f"Auto-setup task start failed: {e!r}")
    log_info("Background tasks started.")


@client.event
async def on_guild_join(guild: discord.Guild):
    """Apply defaults and report the join to the console only."""
    try:
        await auto_setup.setup_guild_defaults(client, guild)
    except Exception as e:
        log_warning(f"Auto-setup failed for {guild.name}: {e!r}")

    log_info(
        "Guild joined: %s (%s) | members=%s | total guilds=%s",
        guild.name,
        guild.id,
        guild.member_count,
        len(client.guilds),
    )

@client.event
async def on_command_completion(context: commands.Context) -> None:
    """Audit command execution to the console, never to Discord."""
    name = getattr(getattr(context, "command", None), "qualified_name", "unknown")
    guild = getattr(context, "guild", None)
    channel = getattr(context, "channel", None)
    log_info(
        "Command executed: %s | user=%s | guild=%s | channel=%s",
        name,
        getattr(getattr(context, "author", None), "id", "?"),
        getattr(guild, "id", "dm"),
        getattr(channel, "id", "?"),
    )


# --- Utility Commands ---
@client.command(name='dbstatus', hidden=True)
@commands.is_owner()
async def dbstatus(ctx: Context):
    """Owner-only: database health, backup and REST recovery status."""
    health = dbhealth.get_health()
    backup = db_backup.get_status()
    rest = cloudbreaker.snapshot()
    lines = [
        f"**Database:** {health.get('status', '?')} — {health.get('databases', 0)} files, "
        f"{round((health.get('size_bytes') or 0) / 1024, 1)} KB",
        f"**Integrity check:** {health.get('last_integrity_check') or 'never'}",
        f"**Corrupt:** {len(health.get('corrupt') or [])} | **Repaired:** {len(health.get('repaired') or [])}",
        f"**Last backup:** {backup.get('last_backup_time') or 'never'} ({backup.get('last_backup_status')})",
        f"**Last restore:** {backup.get('last_restore_time') or 'never'}",
        f"**REST state:** {rest.get('state')} (remaining {rest.get('remaining_s', 0)}s)",
    ]
    await ctx.send("\n".join(lines))


@client.command(name='spotify')
async def spotify(ctx: Context, user: discord.Member = None):
    """Shows what a user is listening to on Spotify."""
    user = user or ctx.author
    spotify_activity = next((activity for activity in user.activities if Spotify and isinstance(activity, Spotify)), None)

    if not spotify_activity:
        return await ctx.send(f"{user.name} is not listening to Spotify.")
    
    embed = discord.Embed(
        title=f"{user.name}'s Spotify",
        description=f"**Listening to:** {spotify_activity.title}",
        color=0x1DB954 # Spotify Green
    )
    embed.set_thumbnail(url=spotify_activity.album_cover_url)
    embed.add_field(name="Artist", value=spotify_activity.artist)
    embed.add_field(name="Album", value=spotify_activity.album)
    embed.set_footer(text=f"Song started at {spotify_activity.created_at.strftime('%H:%M')}")
    await ctx.send(embed=embed)


@client.command(name='makeinvite', aliases=['createinvite', 'makeinv'])
@commands.is_owner()
async def make_invite(ctx: Context, guild_id: int = None):
    """Creates an invite for a specified server (owner only)."""
    if guild_id is None:
        return await ctx.send("Please provide a Guild ID.")
        
    guild = client.get_guild(guild_id)
    if not guild:
        return await ctx.send("Invalid Guild ID. I am not in that server.")

    if guild.system_channel and guild.system_channel.permissions_for(guild.me).create_instant_invite:
        try:
            invite = await guild.system_channel.create_invite(max_age=0, max_uses=0, unique=True, reason="Owner requested invite.")
            return await ctx.send(f"Invite for **{guild.name}**:\n{invite.url}")
        except Exception:
            pass

    for channel in guild.text_channels:
        if channel.permissions_for(guild.me).create_instant_invite:
            try:
                invite = await channel.create_invite(max_age=0, max_uses=0, unique=True, reason="Owner requested invite.")
                return await ctx.send(f"Invite for **{guild.name}** (from #{channel.name}):\n{invite.url}")
            except Exception:
                continue
                
    await ctx.send(f"I don't have 'Create Instant Invite' permission in any channel in **{guild.name}**.")


# --- Webhook Management Commands ---
@client.command(name='create_hook', aliases=['makehook'])
@commands.has_permissions(administrator=True)
async def create_hook(ctx: Context, *, name: str = None):
    """Creates a webhook in the current channel."""
    if name is None:
        return await ctx.send("Please provide a name for the webhook.")
    
    try:
        webhook = await ctx.channel.create_webhook(name=name, reason=f"Created by {ctx.author}")
        embed = discord.Embed(
            title=f"{SUCCESS} Webhook Created",
            description=f"A webhook named **{webhook.name}** was created.",
            color=0xFF0000
        )
        try:
            await ctx.author.send(f"Webhook URL for **{webhook.name}** in **{ctx.channel.name}**:\n||{webhook.url}||", embed=embed)
            await ctx.send("Webhook created. I've sent the URL to your DMs.")
        except Exception:
            await ctx.send(f"Webhook created: **{webhook.name}**\n||{webhook.url}||\n(I could not DM you the URL.)")
    except discord.Forbidden:
        await ctx.send("I don't have permission to create webhooks here.")
    except Exception as e:
        await ctx.send(f"{ERROR} Failed to create webhook: `{e}`")


@client.command(name='delete_hook', aliases=['delhook'])
@commands.has_permissions(administrator=True)
async def delete_hook(ctx: Context, webhook_url: str = None):
    """Deletes a webhook using its URL."""
    if webhook_url is None:
        return await ctx.send("Please provide the webhook URL to delete.")

    try:
        async with aiohttp.ClientSession() as session:
            webhook = discord.Webhook.from_url(webhook_url, session=session)
            await webhook.delete(reason=f"Deleted by {ctx.author}")
        await ctx.send(f"{SUCCESS} Webhook deleted successfully.")
    except (discord.NotFound, ValueError):
        await ctx.send(f"{ERROR} Webhook not found or URL is invalid.")


@client.command(name='list_hooks', aliases=['hooks'])
@commands.has_permissions(administrator=True)
async def list_hooks(ctx: Context):
    """Lists all webhooks in the current channel."""
    try:
        webhooks = await ctx.channel.webhooks()
        if not webhooks:
            return await ctx.send("No webhooks found in this channel.")

        embed = discord.Embed(title=f"Webhooks in #{ctx.channel.name}", color=0xFF0000)
        description = "\n".join([f"**Name:** {wh.name} | **ID:** `{wh.id}`" for wh in webhooks])
        embed.description = description
        await ctx.send(embed=embed)
    except discord.Forbidden:
        await ctx.send("I don't have permission to view webhooks in this channel.")


# --- Game Command ---
@client.command()
async def reaction(ctx: Context):
    """See how fast you can react to the correct emoji."""
    emojis = ["🍪", "🎉", "🧋", "🍒", "🍑", "💸", "🌙", "💕"]
    correct_emoji = random.choice(emojis)
    random.shuffle(emojis)
    
    embed = discord.Embed(
        title="Reaction Test",
        description="I will show an emoji in a few seconds. Get ready to click it!",
        color=0xFF0000
    )
    message = await ctx.send(embed=embed)
    
    for emoji in emojis:
        await message.add_reaction(emoji)
        
    await asyncio.sleep(random.uniform(2.0, 7.0))
    
    embed.description = f"**GET THE {correct_emoji} EMOJI!**"
    await message.edit(embed=embed)
    start_time = time.time()

    def check(reaction, user):
        return (
            reaction.message.id == message.id
            and str(reaction.emoji) == correct_emoji
            and user == ctx.author
        )

    try:
        reaction, user = await client.wait_for("reaction_add", timeout=15.0, check=check)
        end_time = time.time()
        reaction_time = end_time - start_time
        
        embed.description = f"{user.mention} got the {correct_emoji} in **{reaction_time:.2f} seconds**!"
        await message.edit(embed=embed)
    except asyncio.TimeoutError:
        embed.description = "Timeout! You were too slow."
        await message.edit(embed=embed)


# ---API Server for Dashboard Backend ---
import uvicorn
from threading import Thread
from api.server import create_app
from api.dependencies import set_bot

fastapi_app = create_app()
fastapi_app.state.bot = client
fastapi_app.state.startup = startup_state
set_bot(client)

API_ENABLED = os.getenv("API_ENABLED", "true").strip().lower() == "true"
# Render assigns $PORT to every web service — it always wins when present.
API_PORT = int(os.getenv("PORT") or os.getenv("API_PORT") or "8000")
os.environ["API_PORT"] = str(API_PORT)  # keep utils.tunnel pointed at the same port

api_server = None
api_thread = None

def run_api():
    global api_server
    config = uvicorn.Config(app=fastapi_app, host='0.0.0.0', port=API_PORT, log_level="warning")
    server = uvicorn.Server(config)
    api_server = server
    try:
        server.run()
    except Exception as e:
        log_error(f"API server stopped unexpectedly: {e!r}")

def keep_alive():
    """Start the API thread (called from main after DB validation/restore)."""
    global api_thread
    if not API_ENABLED:
        log_warning("API server disabled via API_ENABLED=false")
        return
    if api_thread is not None and api_thread.is_alive():
        return
    log_info(f"API server starting on port {API_PORT}")
    api_thread = Thread(target=run_api, daemon=True, name="support:api")
    api_thread.start()

# --- Cloudflare Tunnel (HTTPS for API) ---
# Imported here but started from main(), after the API socket is listening.
from utils.tunnel import start_tunnel

# --- Graceful shutdown (Render sends SIGTERM on deploy/stop) ---
_shutdown_started = False
_shutdown_task = None

async def shutdown(reason: str) -> None:
    """Stop background work, the API server, the gateway and open DB connections.

    Safe to call from several places (signal handler, ``main``): only the first
    caller performs the cleanup, everybody else waits for it so the process
    never exits while cleanup is still running.
    """
    global _shutdown_started, _shutdown_task

    current = asyncio.current_task()
    if _shutdown_task is not None:
        if _shutdown_task is current:
            return
        try:
            await asyncio.wait_for(asyncio.shield(_shutdown_task), timeout=SHUTDOWN_TIMEOUT)
        except asyncio.TimeoutError:
            log_warning("Timed out waiting for the running shutdown to finish.")
        except Exception as e:
            log_warning(f"Waiting for the running shutdown failed: {e!r}")
        return

    _shutdown_task = current
    _shutdown_started = True
    log_info(f"Shutting down: {reason}")

    try:
        fastapi_app.state.ready = False
    except Exception:
        pass

    for task in (_stats_task, _sync_task, _emoji_task):
        if task is not None and not task.done():
            task.cancel()

    # Cancel the REST recovery/warmup tasks on this loop so they cannot linger
    # or fire a probe while connections are being torn down.
    try:
        await cloudbreaker.stop()
    except Exception as e:
        log_warning(f"Could not stop REST recovery tasks cleanly: {e!r}")

    # Final database backup before closing connections
    try:
        db_backup.stop()
        if db_backup.is_enabled():
            await db_backup.backup_now(reason=f"shutdown ({reason})")
    except Exception as e:
        log_warning(f"Final database backup on shutdown failed: {e!r}")

    if api_server is not None:
        try:
            api_server.should_exit = True
        except Exception as e:
            log_warning(f"Could not stop API server cleanly: {e!r}")
    # uvicorn's should_exit is asynchronous: give the thread a bounded chance
    # to drain requests. daemon=True still guarantees exit if it is stuck.
    if api_thread is not None and api_thread.is_alive():
        try:
            await asyncio.to_thread(api_thread.join, 5.0)
        except Exception as e:
            log_warning(f"Could not join the API thread: {e!r}")

    try:
        if not client.is_closed():
            await client.close()
    except Exception as e:
        log_error(f"Error while closing Discord connection: {e!r}")

    # Every aiosqlite connection owns a non-daemon worker thread; leaving any
    # of them open would hang the process after the gateway is gone.
    open_connections = list(_aiosqlite_connections)
    for connection in open_connections:
        try:
            await connection.close()
        except Exception as e:
            log_warning(f"Could not close a database connection: {e!r}")
    _aiosqlite_connections.clear()
    if open_connections:
        log_info(f"Closed {len(open_connections)} database connection(s).")

    # Stop the health checker first, then close every aiohttp session
    # (shared client, cogs that registered theirs, owner.py's client.session)
    # so the process never logs "Unclosed client session".
    try:
        await keepalive.stop()
    except Exception as e:
        log_warning(f"Could not stop KeepAlive cleanly: {e!r}")

    extra_session = getattr(client, "session", None)
    if extra_session is not None and hasattr(extra_session, "close") \
            and not getattr(extra_session, "closed", True):
        try:
            await extra_session.close()
        except Exception:
            pass

    # Lavalink: Pool.close() tears down websockets/players but leaves each
    # Node's aiohttp session open, so close those sessions too.
    try:
        import wavelink
        pool_nodes = list(wavelink.Pool.nodes.values())
        await wavelink.Pool.close()
        lavalink_node = getattr(client, "lavalink_node", None)
        if lavalink_node is not None and lavalink_node not in pool_nodes:
            pool_nodes.append(lavalink_node)
        for _node in pool_nodes:
            _session = getattr(_node, "_session", None)
            if _session is not None and not _session.closed:
                await _session.close()
    except Exception as e:
        log_warning(f"Could not close Lavalink cleanly: {e!r}")

    try:
        await http_client.close()
    except Exception as e:
        log_warning(f"Could not close HTTP sessions: {e!r}")

    log_info("Support shut down cleanly.")


def _install_signal_handlers(loop) -> None:
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(
                sig,
                lambda s=sig: asyncio.ensure_future(shutdown(f"received signal {s.name}")),
            )
            continue
        except (NotImplementedError, RuntimeError, ValueError):
            pass
        # Windows (and some embeds) cannot use loop.add_signal_handler.
        try:
            def _handler(s, _f, _loop=loop):
                try:
                    _loop.call_soon_threadsafe(
                        lambda: asyncio.ensure_future(
                            shutdown(f"received signal {signal.Signals(s).name}")
                        )
                    )
                except RuntimeError:
                    # The loop is already closed - the process is exiting.
                    pass

            signal.signal(sig, _handler)
        except (OSError, ValueError, RuntimeError):
            log_warning(f"Signal handler for {sig.name} is unavailable on this platform.")


# --- Main Bot Execution ---
exit_code = 0

async def _db_maintenance_loop() -> None:
    """Hourly: remove expired temp/quarantine files (retention 48h)."""
    while not _shutdown_started:
        await asyncio.sleep(3600)
        try:
            await dbhealth.cleanup_temp_files(max_age_hours=48.0)
        except Exception as e:
            log_warning(f"DB maintenance cycle failed: {e!r}")


async def main():
    global exit_code
    _install_signal_handlers(asyncio.get_running_loop())
    try:
        cloudbreaker.report_starting()
    except Exception:
        pass
    # ONE health checker for the whole process (never started from on_ready,
    # so reconnects/reloads cannot create duplicate timers).
    keepalive.start()

    # --- Startup sequence: config -> databases -> restore -> Discord ---
    # Database validation + migrations run BEFORE login so a corrupt or
    # half-migrated DB never comes up under a live bot. A Discord outage
    # must not block any of this (and never blocks the API server, which
    # is already listening).
    try:
        health = await dbhealth.validate_all(
            restore_callback=lambda name: db_backup.restore_single_file(TOKEN, name)
        )
        log_info(f"[DATABASE] Startup validation: {health.get('status')} "
                 f"({health.get('databases')} databases)")
        if health.get("status") == "degraded":
            try:
                cloudbreaker.report_degraded("database validation degraded")
            except Exception:
                pass
        migrations = await dbhealth.apply_migrations()
        if migrations:
            log_info(f"[DATABASE] Applied migrations: {', '.join(migrations)}")
        # Periodic temp-file maintenance (expired .tmp/.corrupt copies).
        asyncio.create_task(_db_maintenance_loop(), name="support:db_maintenance")
    except Exception as e:
        log_warning(f"Database validation skipped: {e!r}")

    # Auto-restore databases from Discord backup if on a fresh Render container
    try:
        await db_backup.restore_if_needed(bot_token=TOKEN)
    except Exception as e:
        log_warning(f"Startup database restore skipped: {e!r}")

    # Only now expose the API: no browser can hit an unvalidated/half-restored
    # database. Readiness remains true during a Discord outage so the
    # dashboard stays usable while the gateway reconnects.
    keep_alive()
    try:
        start_tunnel()
    except Exception as e:
        log_warning(f"Cloudflare tunnel start skipped: {e!r}")
    fastapi_app.state.ready = True
    log_info("API readiness: ready")

    async with client:
        try:
            log_info("Connecting to Discord...")

            attempt = 0
            rate_limit_waits = 0
            delay = 1.0
            non_rate_failures = 0
            using_ipv6 = False
            _set_startup(phase="connecting", attempt=0, last_error=None, next_retry_in=None)
            while True:
                # Single-login-attempt slot: never two concurrent client.start
                # calls (guards against accidental loop duplication).
                if not cloudbreaker.begin_login():
                    await asyncio.sleep(1)
                    continue
                try:
                    # discord.py owns the gateway: it reconnects and resumes sessions
                    # on its own, this call only returns after a clean close().
                    try:
                        cloudbreaker.report_connecting()
                    except Exception:
                        pass
                    await client.start(TOKEN)
                    if _shutdown_started:
                        log_info("Discord client closed.")
                    else:
                        log_error("Discord client stopped unexpectedly - exiting so Render can restart the service.")
                        exit_code = 1
                    return

                except ExtensionLoadError as e:
                    # A critical part of the bot (its cogs) could not load —
                    # never pretend to be healthy.
                    log_error(f"Support failed to start. Reason: {e}")
                    _set_startup(phase="failed", last_error=str(e), next_retry_in=None)
                    try:
                        cloudbreaker.report_failed(f"cog load failed: {e}")
                    except Exception:
                        pass
                    exit_code = 1
                    return

                except (discord.LoginFailure, discord.PrivilegedIntentsRequired) as e:
                    log_error(f"Discord rejected the login: {e!r}")
                    log_error("Check the TOKEN environment variable in Render and the "
                              "privileged intents in the Discord Developer Portal.")
                    log_error("Support failed to start. Reason: invalid Discord credentials or intents.")
                    _set_startup(phase="failed", last_error=repr(e), next_retry_in=None)
                    try:
                        cloudbreaker.report_failed(f"login rejected: {type(e).__name__}")
                    except Exception:
                        pass
                    exit_code = 1
                    return

                except discord.HTTPException as e:
                    if getattr(e, "status", None) == 401:
                        log_error("Discord API refused the connection (HTTP 401).")
                        log_error("Check the TOKEN environment variable in Render.")
                        log_error("Support failed to start. Reason: Discord rejected the configured token.")
                        _set_startup(phase="failed", last_error="Discord rejected the token (HTTP 401)",
                                     next_retry_in=None)
                        try:
                            cloudbreaker.report_failed("token rejected (HTTP 401)")
                        except Exception:
                            pass
                        exit_code = 1
                        return
                    if getattr(e, "status", None) == 403:
                        body = str(e).lower()
                        if "<html" in body or "cloudflare" in body or "1015" in body:
                            # Cloudflare edge block during login - not a token
                            # verdict. Retry with cooldown instead of dying
                            # instantly (Render would restart-loop us).
                            failure = e
                        else:
                            log_error("Discord API refused the connection (HTTP 403).")
                            log_error("Check the TOKEN environment variable in Render and the "
                                      "privileged intents in the Discord Developer Portal.")
                            log_error("Support failed to start. Reason: Discord rejected the configured token.")
                            try:
                                cloudbreaker.report_failed("login forbidden (HTTP 403)")
                            except Exception:
                                pass
                            exit_code = 1
                            return
                    else:
                        failure = e

                except CloudflareBanError as e:
                    failure = e

                except (discord.GatewayNotFound, aiohttp.ClientError,
                        asyncio.TimeoutError, OSError) as e:
                    failure = e

                except Exception as e:
                    failure = e
                    log_warning(f"Unexpected error while starting: {describe_http_failure(e)}")
                    if "<html" not in str(e).lower() and "<!doctype" not in str(e).lower():
                        traceback.print_exc()
                finally:
                    cloudbreaker.end_login()

                # --- Recoverable failure: bounded exponential backoff (1→30s) ---
                if client.is_closed():
                    log_error("Discord client closed during startup - exiting so Render can restart the service.")
                    exit_code = 1
                    return

                attempt += 1

                # aiohttp 3.14+ ClientSession.close() also CLOSES the shared
                # TCPConnector, and discord.py's static_login() REUSES that
                # connector for its next session. Left as-is, every retry after
                # a close() would create a session bound to a closed connector
                # and die instantly with "RuntimeError: Session is closed".
                # Close the session (to avoid "Unclosed client session" leaks)
                # and reset the connector to MISSING so static_login() builds a
                # fresh TCPConnector(limit=0) on the next attempt.
                try:
                    await client.http.close()
                except Exception:
                    pass
                try:
                    client.http.connector = MISSING
                    setattr(client.http, "_HTTPClient__session", None)
                except Exception:
                    pass

                failure_status = getattr(failure, "status", None)
                failure_body = str(failure).lower()
                is_rate_limited = isinstance(failure, (discord.HTTPException, CloudflareBanError)) and (
                    isinstance(failure, CloudflareBanError)
                    or failure_status == 429
                    or (
                        failure_status == 403
                        and ("<html" in failure_body
                             or "cloudflare" in failure_body
                             or "1015" in failure_body)
                    )
                )

                last_error_text = describe_http_failure(failure)
                next_phase = "retrying"

                if is_rate_limited:
                    # IPv6 escape hatch: a 429 means THIS route is edge-blocked.
                    # Probe IPv6 once; when it answers cleanly, force the next
                    # attempt (REST login + gateway) over it.
                    #
                    # Disabled by default: Render Singapore has no IPv6 DNS
                    # (every probe fails with a DNS error — pure log noise).
                    # Set DISCORD_IPV6_NETCHECK=true to re-enable the probe.
                    # Skipped entirely when a proxy is configured: swapping the
                    # local address family does not change the exit IP Discord
                    # sees (so it cannot lift the block), and forcing AF_INET6
                    # would make the connection to the proxy itself fail.
                    if DISCORD_PROXY or _ipv6_unavailable:
                        pass
                    elif os.getenv("DISCORD_IPV6_NETCHECK", "false").strip().lower() != "true":
                        pass  # noisy IPv6 checks disabled (Render has no IPv6)
                    elif not using_ipv6:
                        try:
                            if not await _discord_blocked_over(socket.AF_INET6):
                                client.http.connector = aiohttp.TCPConnector(
                                    limit=0, family=socket.AF_INET6)
                                using_ipv6 = True
                                log_info("[netcheck] IPv6 route is clean - "
                                         "forcing Discord traffic over IPv6")
                        except Exception:
                            # No route / no DNS for IPv6: cache the negative
                            # result so we stop probing entirely.
                            globals()["_ipv6_unavailable"] = True
                    else:
                        # This attempt already ran over IPv6 and was still
                        # blocked: fall back to the default family next round.
                        using_ipv6 = False

                    # --- Honest cooldown handling -------------------------------
                    # Parse Retry-After from BOTH the header and the JSON body;
                    # the longest valid value wins. Sleep the FULL server
                    # cooldown (monotonic), then ONE controlled retry. Never
                    # log/report a clamped poll interval as the cooldown.
                    rate_limit_waits += 1
                    headers_hint = _rate_limit_headers(failure)
                    try:
                        retry_after = cloudbreaker.parse_retry_after(failure)
                    except Exception:
                        retry_after = 0.0
                    try:
                        body_kind = cloudbreaker._body_kind_of(failure)
                    except Exception:
                        body_kind = "?"
                    if headers_hint:
                        last_error_text = describe_http_failure(failure) + " | " + " ".join(
                            f"{k}={v}" for k, v in headers_hint.items())
                    last_error_text += f" | body={body_kind}"

                    # The patched HTTPClient already trips the breaker for
                    # long-Retry-After/HTML 429s, and login goes through the
                    # same HTTPClient, so the breaker is normally already
                    # tripped by the time we reach here. Report a long
                    # Retry-After (real edge ban) as a fallback; a short one
                    # is a transient route rate limit and must not suppress
                    # all Discord REST.
                    if retry_after >= cloudbreaker.EDGE_BAN_MIN_RETRY_AFTER:
                        try:
                            cloudbreaker.report_ban(
                                min(retry_after, RATE_LIMIT_RETRY_AFTER_CAP))
                        except Exception:
                            pass

                    ban_left = 0.0
                    try:
                        ban_left = cloudbreaker.seconds_left()
                    except Exception:
                        pass

                    server_cooldown = max(retry_after, ban_left)
                    if cloudbreaker.is_banned():
                        # Honour the FULL server cooldown: sleep until it
                        # expires, then make one controlled recovery attempt.
                        # (Mid-ban login polls renew the Cloudflare block.)
                        wait_time = cloudbreaker.suggested_wait()
                        next_phase = "blocked"
                    else:
                        # Short route-level limit: wait the server-specified
                        # Retry-After (or the exponential ladder when absent).
                        # A login 429 with NO usable Retry-After gets a 300s
                        # floor: these are edge-related more often than not,
                        # and tighter polling just renews the block.
                        ladder = min(RATE_LIMIT_BASE_WAIT * (2 ** (rate_limit_waits - 1)),
                                     RATE_LIMIT_MAX_WAIT)
                        if retry_after <= 0:
                            ladder = max(ladder, 300.0)
                        wait_time = max(
                            ladder,
                            min(retry_after, RATE_LIMIT_RETRY_AFTER_CAP),
                            5.0,
                        )
                        next_phase = "retrying"

                    next_attempt_utc = time.strftime(
                        "%Y-%m-%d %H:%M:%SZ", time.gmtime(time.time() + wait_time))
                    cooldown_desc = (f"server cooldown {server_cooldown:.0f}s"
                                     if server_cooldown > 0 else "no Retry-After")
                    log_discord_once(
                        f"login-429-{rate_limit_waits}",
                        f"429 during login - {cooldown_desc}; next permitted "
                        f"login attempt {next_attempt_utc} (in {wait_time:.0f}s, "
                        f"wait {rate_limit_waits}/{MAX_RATE_LIMIT_WAITS})"
                        + (f" | {' '.join(f'{k}={v}' for k, v in headers_hint.items())}"
                           if headers_hint else ""),
                    )
                    non_rate_failures = 0
                else:
                    using_ipv6 = False
                    non_rate_failures += 1
                    # Only CONSECUTIVE non-rate-limit failures count: a single
                    # network blip after hours of cooldown must not exit the
                    # process (a restart would reset the whole rate-limit
                    # ladder back to 120s), but a real crash loop still exits.
                    if non_rate_failures >= MAX_START_ATTEMPTS:
                        log_error(f"Support failed to start after {MAX_START_ATTEMPTS} "
                                  f"consecutive attempts.")
                        log_error(f"Reason: {describe_http_failure(failure)}")
                        _set_startup(phase="failed", last_error=describe_http_failure(failure),
                                     next_retry_in=None)
                        exit_code = 1
                        return
                    wait_time = min(delay, 30.0)
                    delay *= 2

                _set_startup(phase=next_phase, attempt=attempt,
                             last_error=last_error_text,
                             next_retry_in=int(wait_time))
                if next_phase == "retrying" and not is_rate_limited:
                    # Non-rate-limit failures only. 429s already logged the
                    # REAL server cooldown and next-attempt time above —
                    # never report a clamped poll interval as the cooldown.
                    log_warning(f"Temporary connection failure ({describe_http_failure(failure)}) - "
                                f"retrying in {wait_time:.0f}s (attempt {attempt})")
                await asyncio.sleep(wait_time)
        finally:
            # Also runs on fatal startup errors so the API server and any
            # background work are stopped before the process exits.
            await shutdown("process exiting")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log_info("Interrupted - exiting.")
    except SystemExit:
        raise
    except Exception as e:
        log_error(f"Support failed to start. Reason: {e!r}")
        traceback.print_exc()
        exit_code = 1
    sys.exit(exit_code)

