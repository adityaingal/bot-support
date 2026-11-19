# Shared helpers for antinuke listeners — fixed versions of the broken
# per-file copies (rate-limiter blackout, infinite HTTP retry loops).

from __future__ import annotations

import asyncio
import datetime

import discord


def can_fetch_audit(
    store: dict,
    guild_id: int,
    event_name: str,
    max_requests: int = 100,
    interval: float = 10.0,
    cooldown_duration: float = 0.0,
) -> bool:
    """Allow bursts of events during a real nuke.

    The old copy set a 300s blackout after 5 events in 10s — which disabled
    antinuke exactly when a nuke was happening. Now: high burst limit and
    no long blackout (cooldown_duration=0 disables it).
    """
    now = datetime.datetime.now()
    limits = store.setdefault(guild_id, {})
    timestamps = limits.setdefault(event_name, [])
    timestamps.append(now)
    timestamps = [t for t in timestamps if (now - t).total_seconds() <= interval]
    limits[event_name] = timestamps
    return len(timestamps) <= max_requests


async def fetch_audit_entry(
    guild: discord.Guild,
    action: discord.AuditLogAction,
    target_id: int | None = None,
    *,
    max_age_ms: float = 3_600_000,
    limit: int = 10,
    retries: int = 3,
) -> discord.AuditLogEntry | None:
    """Fetch a recent audit-log entry, optionally matching target id.

    Retries a few times (Discord audit logs can lag ~1s behind the event)
    instead of a single sleep(1) + silent swallow.
    """
    if not guild.me or not guild.me.guild_permissions.view_audit_log:
        return None

    for attempt in range(retries):
        if attempt:
            await asyncio.sleep(0.75)
        try:
            async for entry in guild.audit_logs(action=action, limit=limit):
                age_ms = (datetime.datetime.now(pytz_utc()) - entry.created_at).total_seconds() * 1000
                if age_ms >= max_age_ms:
                    return None
                if target_id is None:
                    return entry
                target = entry.target
                if target is None:
                    continue
                # Webhook audit targets are Webhook objects — match by channel too.
                if getattr(target, "id", None) == target_id:
                    return entry
                if getattr(target, "channel_id", None) == target_id:
                    return entry
                if getattr(target, "guild_id", None) == target_id:
                    return entry
        except discord.Forbidden:
            return None
        except discord.HTTPException:
            continue
        except Exception:
            return None
    return None


def pytz_utc():
    import pytz
    return pytz.utc


async def ban_with_retry(
    guild: discord.Guild,
    user: discord.abc.User,
    *,
    reason: str,
    retries: int = 3,
) -> bool:
    """Ban a user; never loop forever on non-429 HTTP errors."""
    for _ in range(retries):
        try:
            await guild.ban(user, reason=reason)
            return True
        except discord.Forbidden:
            return False
        except discord.HTTPException as e:
            if e.status == 429:
                retry_after = (e.response.headers.get("Retry-After") or "1") if e.response else "1"
                try:
                    await asyncio.sleep(float(retry_after))
                except (TypeError, ValueError):
                    await asyncio.sleep(1)
                continue
            # 400 already banned / 404 unknown user etc. — give up
            return False
        except Exception:
            return False
    return False


async def unban_with_retry(
    guild: discord.Guild,
    user: discord.abc.User,
    *,
    reason: str,
    retries: int = 3,
) -> bool:
    for _ in range(retries):
        try:
            await guild.unban(user, reason=reason)
            return True
        except discord.Forbidden:
            return False
        except discord.NotFound:
            return False  # not banned — nothing to revert
        except discord.HTTPException as e:
            if e.status == 429:
                retry_after = (e.response.headers.get("Retry-After") or "1") if e.response else "1"
                try:
                    await asyncio.sleep(float(retry_after))
                except (TypeError, ValueError):
                    await asyncio.sleep(1)
                continue
            return False
        except Exception:
            return False
    return False


async def is_extra_owner(guild_id: int, user_id: int) -> bool:
    import aiosqlite
    try:
        async with aiosqlite.connect("db/anti.db") as db:
            async with db.execute(
                "SELECT 1 FROM extraowners WHERE guild_id = ? AND owner_id = ?",
                (guild_id, user_id),
            ) as cur:
                return await cur.fetchone() is not None
    except Exception:
        return False
