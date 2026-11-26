# ╔══════════════════════════════════════════════════════════════════╗
# ║                                                                  ║
# ║   ░█▀▀░█▀█░█▀▄░█▀▀░█░█   ░█▀▄░█▀▀░█░█░█▀▀                     ║
# ║   ░█░░░█░█░█░█░█▀▀░▄▀▄   ░█░█░█▀▀░▀▄▀░▀▀█                     ║
# ║   ░▀▀▀░▀▀▀░▀▀░░▀▀▀░▀░▀   ░▀▀░░▀▀▀░░▀░░▀▀▀                     ║
# ║                                                                  ║
# ║            © 2026 OGADI — All Rights Reserved                    ║
# ║                                                                  ║
# ║   discord  ──  https://discord.gg/UVRWygSpJq                    ║
# ╚══════════════════════════════════════════════════════════════════╝

"""Guild join/leave diagnostics.

Console-only by design: neither listener sends an announcement to Discord.
The previous version created a second ``zyrox()`` at import time, used a
hardcoded log-channel ID, and posted embeds to that channel and to ``general``.
All of that was automatic traffic unrelated to a user command.
"""

import time
from discord.ext import commands

from core import Cog
from utils.logging_setup import get_logger

_LOG = get_logger("guilds")


class Guild(Cog):
    def __init__(self, client):
        self.client = client
        self.recently_removed_guilds = set()
        self._removal_timestamps = {}

    @commands.Cog.listener(name="on_guild_join")
    async def on_guild_add(self, guild):
        _LOG.info(
            "[Guild] Joined: %s (%s) | members=%s | total guilds=%s",
            guild.name,
            guild.id,
            getattr(guild, "member_count", None),
            len(self.client.guilds),
        )

    @commands.Cog.listener(name="on_guild_remove")
    async def on_guild_remove(self, guild):
        current_time = time.time()
        last_removal = self._removal_timestamps.get(guild.id, 0.0)
        if current_time - last_removal < 60:
            return

        self.recently_removed_guilds.add(guild.id)
        self._removal_timestamps[guild.id] = current_time
        if len(self.recently_removed_guilds) > 100:
            self.recently_removed_guilds.clear()

        _LOG.info(
            "[Guild] Left: %s (%s) | total guilds=%s",
            guild.name,
            guild.id,
            len(self.client.guilds),
        )


async def setup(bot):
    await bot.add_cog(Guild(bot))
