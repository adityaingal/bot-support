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

import logging

import discord
from discord.ext import commands
from utils.Tools import *
from utils.emoji import TICK, ERROR, CROSS

_LOGGER = logging.getLogger("support.say")

class Say(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_command(name="msg", aliases=["say", "announce", "send"], help="Send a normal message to a channel.")
    @blacklist_check()
    @ignore_check()
    @commands.has_permissions(administrator=True)
    @commands.cooldown(1, 6, commands.BucketType.user)
    @commands.max_concurrency(1, per=commands.BucketType.default, wait=False)
    async def msg(self, ctx, channel: discord.TextChannel = None, *, message: str = None):
        if message is None:
            if channel is not None:
                message = channel
                channel = None
            else:
                prefix = getattr(ctx, "prefix", ">") or ">"
                error = discord.Embed(
                    description=f"{CROSS} Usage: `{prefix}say <#channel> <message>`",
                    color=0xFF0000,
                )
                return await ctx.send(embed=error)

        if channel is None:
            channel = ctx.channel

        # Compute the destination before sending so every error handler can
        # describe it. Previously `dest` was assigned only after a successful
        # send, making the Forbidden handler raise UnboundLocalError.
        dest = f"#{getattr(channel, 'name', 'unknown')} ({getattr(channel, 'id', '?')})"

        try:
            await channel.send(message)
        except discord.Forbidden:
            error = discord.Embed(
                description=f"{ERROR} Cannot send to {dest} — no permission in that channel.",
                color=0xFF0000,
            )
            return await ctx.send(embed=error)
        except Exception:
            # Internal details belong in the console, never in Discord.
            _LOGGER.exception(
                "Failed to send msg command response to %s", dest
            )
            error = discord.Embed(
                description=f"{ERROR} Failed to send the message. Check the console logs.",
                color=0xFF0000,
            )
            return await ctx.send(embed=error)

        success = discord.Embed(description=f"{TICK} Message sent to {dest}.", color=0xFF0000)
        await ctx.send(embed=success)

async def setup(bot):
    await bot.add_cog(Say(bot))
