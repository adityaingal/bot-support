# ╔══════════════════════════════════════════════════════════════════╗
# ║                                                                  ║
# ║   ░█▀▀░█▀█░█▀▄░█▀▀░█░█   ░█▀▄░█▀▀░█░█░█▀▀                     ║
# ║   ░░░░█░█░█░█░█▀▀░▄▀▄   ░█░█░█▀▀░▀▄▀░▀▀█                     ║
# ║   ░▀▀▀░▀▀▀░▀▀░░▀▀▀░▀░▀   ░▀▀░░▀▀▀░░▀░░▀▀▀                     ║
# ║                                                                  ║
# ║            © 2026 OGADI — All Rights Reserved                    ║
# ║                                                                  ║
# ║   discord  ──  https://discord.gg/UVRWygSpJq                    ║
# ║                                                                  ║
# ╚══════════════════════════════════════════════════════════════════╝

"""Bot-wide command access control.

Policy (chosen by the bot owner):
  - Bot-global / developer commands keep their own ``@commands.is_owner()``
    checks — only people in OWNER_IDS may run them.
  - Server commands that require access run ONLY for: the bot developer,
    the server owner, or a member with the Administrator permission.
  - Everything else (fun, info, utility) stays open to every member.

The privileged set is detected from the command's own
``has_permissions(...)`` declaration, so moderation and config commands are
covered automatically without maintaining a giant name list. Config
commands that forgot a permission check are listed in EXTRA_PRIVILEGED
below (edit that set to extend the policy).
"""

from __future__ import annotations

import logging

import discord
from discord.ext import commands

from utils.config import OWNER_IDS
from utils.emoji import DENIED

_log = logging.getLogger(__name__)

# Qualified names of config/toggle commands that require access but do not
# declare has_permissions(...). Keep in sync when adding new setup commands.
EXTRA_PRIVILEGED = frozenset({
    "automod", "automod ignore", "automod unignore",
    "autoresponder",
    "counting",
    "filter", "filter enable", "filter disable",
    "ai activate", "ai deactivate", "ai database-clear",
    "ai conversation-clear", "ai roleplay-enable", "ai roleplay-disable",
    "leveling blacklist", "leveling blacklist add",
    "leveling blacklist remove", "leveling blacklist list",
    "setnotif", "notify reset",
    "topcheck enable", "topcheck disable",
    "vanityroles", "vanityroles setup", "vanityroles reset",
    "voice mute", "voice unmute", "voice deafen", "voice undeafen",
    "greet", "blacklistword", "ticket", "extraowner", "log",
    "emergency enable", "emergency disable", "emergency authorise",
    "emergency add", "emergency remove", "emergency list",
    "emergency role add", "emergency role remove", "emergency role list",
    "emergencysituation", "emergencyrestore",
    "customrole staff", "customrole girl", "customrole vip",
    "customrole guest", "customrole friend",
})


def is_bot_dev(user) -> bool:
    return getattr(user, "id", None) in OWNER_IDS


# Per-(channel, user) throttle for the deny embed. Without it a user
# spamming gated commands — or running .help, which probes every command
# via can_run() — gets one Access Denied reply per message/command and
# floods the channel; repeated denials inside the window are silently
# dropped (the command still never runs).
_DENY_COOLDOWN = 10.0
_last_denied: dict = {}
_MAX_DENIED_KEYS = 5000


def _deny_throttled(channel_id, user_id) -> bool:
    import time
    key = (channel_id, user_id)
    now = time.monotonic()
    if len(_last_denied) > _MAX_DENIED_KEYS:
        _last_denied.clear()
    last = _last_denied.get(key)
    if last is not None and now - last < _DENY_COOLDOWN:
        return True
    _last_denied[key] = now
    return False


def _is_help_probe(ctx: commands.Context) -> bool:
    """True when check_command_access is reached from HelpCommand.filter_commands.

    filter_commands() calls cmd.can_run(help_ctx) for every command; can_run
    temporarily swaps ctx.command but leaves ctx.invoked_with as "help"/"h".
    A real invocation always has invoked_with matching the command path.
    Never reply during a probe — it would send one embed per gated command.
    """
    # Explicit probe flag set by HelpCommand.filter_commands (most robust).
    if getattr(ctx, "_help_probe", False):
        return True
    bot = getattr(ctx, "bot", None)
    help_cmd = bot.get_command("help") if bot else None
    invoked = (ctx.invoked_with or "").lower()
    if help_cmd is not None:
        names = {help_cmd.name.lower(), *(a.lower() for a in help_cmd.aliases)}
        return invoked in names
    return invoked in {"help", "h"}


def _bool_dict_in_closure(func) -> dict | None:
    """Return a non-empty bool-valued dict captured by ``func``, if any."""
    for cell in getattr(func, "__closure__", None) or ():
        try:
            value = cell.cell_contents
        except ValueError:
            # Empty cell (deleted local): no metadata to recover.
            continue
        if (
            isinstance(value, dict)
            and value
            and all(isinstance(flag, bool) for flag in value.values())
        ):
            return value
    return None


def _permission_requirements(cmd) -> dict | None:
    """Return the has_permissions(...) dict captured by a command's checks.

    Both ``owner_bypass`` and discord.py's own ``commands.check()`` hide the
    original predicate behind an async wrapper and keep it in ``__wrapped__``.
    Walk that chain (with a cycle guard) so the permission declaration stays
    discoverable; direct closures are checked first, so plain checks behave
    exactly as before.
    """
    for check in getattr(cmd, "checks", None) or ():  # empty for bare groups
        seen: set[int] = set()
        current = check
        while current is not None and id(current) not in seen:
            seen.add(id(current))
            found = _bool_dict_in_closure(current)
            if found is not None:
                return found
            current = getattr(current, "__wrapped__", None)
    return None


async def _deny(ctx: commands.Context, description: str) -> None:
    # Mark first: whether we reply, throttle, or probe, Errors.py must not
    # send a second "You can't use …" for the same denial.
    ctx._access_denied_replied = True
    # Help's filter_commands probes every command via can_run() — never
    # reply there, or .help floods the channel with one embed per gated command.
    if _is_help_probe(ctx):
        return
    # Throttle: repeated denials from the same user in the same channel
    # inside the cooldown window are silently dropped.
    if _deny_throttled(ctx.channel.id if ctx.channel else None, ctx.author.id):
        return
    embed = discord.Embed(
        title=f"{DENIED} Access Denied",
        description=description,
        color=0x000000,
    )
    embed.set_footer(
        text=f"“{ctx.command.qualified_name}” requested by {ctx.author}",
        icon_url=ctx.author.avatar.url if getattr(ctx.author, "avatar", None)
        else ctx.author.default_avatar.url,
    )
    try:
        await ctx.send(embed=embed)
    except discord.HTTPException:
        pass


async def check_command_access(ctx: commands.Context) -> bool:
    """Global access gate. Returns True when the command may run."""
    cmd = ctx.command
    if cmd is None:
        return True

    if is_bot_dev(ctx.author):
        return True

    requirements = None
    # Walk the command and its parents: a subcommand inherits the group gate.
    current = cmd
    while current is not None and requirements is None:
        requirements = _permission_requirements(current)
        current = getattr(current, "parent", None)

    privileged = (
        requirements is not None and not requirements.get("administrator")
    ) or cmd.qualified_name in EXTRA_PRIVILEGED

    if not privileged:
        return True

    if ctx.guild is None:
        await _deny(ctx, "**This is a server command** — it can only be used inside a server.")
        return False

    author = ctx.author
    if ctx.guild.owner_id == author.id or author == getattr(ctx.guild, "owner", None):
        return True

    guild_permissions = getattr(author, "guild_permissions", None)
    if guild_permissions is not None and getattr(guild_permissions, "administrator", False):
        return True

    await _deny(
        ctx,
        f"{author.mention} **Administrator or the server owner** is required "
        f"to use `{ctx.command.qualified_name}`.",
    )
    return False


def _interaction_command_name(interaction) -> str:
    """Name used for both EXTRA_PRIVILEGED lookups and the denial embed."""
    cmd = getattr(interaction, "command", None)
    return (
        getattr(cmd, "qualified_name", None)
        or getattr(cmd, "name", None)
        or "this command"
    )


async def _deny_interaction(interaction, description: str) -> None:
    # Mark first: an error handler or a repeated call must not answer twice.
    interaction._access_denied_replied = True
    embed = discord.Embed(
        title=f"{DENIED} Access Denied",
        description=description,
        color=0x000000,
    )
    user = getattr(interaction, "user", None)
    if user is not None:
        avatar = getattr(user, "avatar", None) or getattr(user, "default_avatar", None)
        embed.set_footer(
            text=f"“{_interaction_command_name(interaction)}” requested by {user}",
            icon_url=getattr(avatar, "url", None),
        )
    try:
        await interaction.response.send_message(embed=embed, ephemeral=True)
    except (discord.HTTPException, discord.InteractionResponded):
        # Already acknowledged, or Discord rejected the response. Log the
        # exception (never print tokens/secrets) instead of hiding the failure.
        _log.warning("Could not send interaction access denial", exc_info=True)


async def check_interaction_access(interaction) -> bool:
    """Application-command counterpart of :func:`check_command_access`.

    Uses interaction-only data (``user``, ``guild``, ``permissions`` and the
    invoked ``command``) and answers denials with a single ephemeral response.
    The policy is identical: developer, guild owner and Administrator pass;
    other members only reach commands with no privileged requirement.
    """
    actor = getattr(interaction, "user", None)
    if is_bot_dev(actor):
        return True

    cmd = getattr(interaction, "command", None)
    requirements = None
    current = cmd
    seen: set[int] = set()
    while current is not None and requirements is None and id(current) not in seen:
        seen.add(id(current))
        requirements = _permission_requirements(current)
        current = getattr(current, "parent", None)

    name = _interaction_command_name(interaction)
    privileged = (
        (requirements is not None and not requirements.get("administrator"))
        or name in EXTRA_PRIVILEGED
    )
    if not privileged:
        return True

    guild = getattr(interaction, "guild", None)
    if guild is None:
        await _deny_interaction(
            interaction,
            "**This is a server command** — it can only be used inside a server.",
        )
        return False

    if getattr(guild, "owner_id", None) == getattr(actor, "id", None):
        return True

    permissions = getattr(interaction, "permissions", None)
    if permissions is None:
        permissions = getattr(actor, "guild_permissions", None)
    if permissions is not None and getattr(permissions, "administrator", False):
        return True

    mention = getattr(actor, "mention", None) or f"<@{getattr(actor, 'id', '')}>"
    await _deny_interaction(
        interaction,
        f"{mention} **Administrator or the server owner** is required "
        f"to use `{name}`.",
    )
    return False
