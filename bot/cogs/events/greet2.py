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

import discord
import aiosqlite
import json
import asyncio
import logging
from discord.ext import commands
from utils.db_paths import resolve_db_path
from utils import welcome_config as wc

log = logging.getLogger(__name__)
WELCOME_DB = resolve_db_path("welcome.db")


class greet(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.join_queue = {}
        self.processing = set()

    async def safe_format(self, text, placeholders):
        """Kept for backwards compatibility with any code calling it directly."""
        return wc.format_placeholders(text, placeholders)

    @commands.Cog.listener()
    async def on_member_join(self, member):
        if member.guild.id not in self.join_queue:
            self.join_queue[member.guild.id] = []
        self.join_queue[member.guild.id].append(member)
        if member.guild.id not in self.processing:
            self.processing.add(member.guild.id)
            await self.process_queue(member.guild)

    async def process_queue(self, guild):
        # A member can join before the command cog's async migration adds the
        # `enabled` column, so upgrade a legacy schema here as well.
        try:
            await asyncio.to_thread(wc.ensure_schema, WELCOME_DB)
        except Exception:
            log.exception("Could not ensure welcome schema for guild %s", guild.id)
            self.processing.discard(guild.id)
            return

        while self.join_queue[guild.id]:
            member = self.join_queue[guild.id].pop(0)
            try:
                async with aiosqlite.connect(WELCOME_DB) as db:
                    async with db.execute(
                        "SELECT welcome_type, welcome_message, channel_id, embed_data, "
                        "auto_delete_duration, enabled FROM welcome WHERE guild_id = ?",
                        (guild.id,),
                    ) as cursor:
                        row = await cursor.fetchone()
            except Exception:
                log.exception("Could not read welcome config for guild %s", guild.id)
                continue

            if row is None:
                continue
            welcome_type, welcome_message, channel_id, embed_data, auto_delete_duration, enabled = row
            if not enabled:
                continue
            welcome_channel = self.bot.get_channel(channel_id)
            if not welcome_channel:
                continue

            placeholders = wc.placeholder_values(member, guild)
            sent_message = None
            try:
                if welcome_type == "simple" and welcome_message:
                    content = wc.format_placeholders(welcome_message, placeholders)
                    sent_message = await welcome_channel.send(content=content)
                elif welcome_type == "embed" and embed_data:
                    cfg = wc.validate_config(json.loads(embed_data))
                    content, embed = wc.build_welcome(cfg, placeholders)
                    sent_message = await welcome_channel.send(content=content, embed=embed)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                log.warning("Invalid saved welcome config for guild %s: %s", guild.id, exc)
                continue
            except discord.Forbidden:
                log.info("Missing permission to send welcome in guild %s", guild.id)
                continue
            except discord.HTTPException as exc:
                if exc.code == 50035 or exc.status == 429:
                    await asyncio.sleep(1)
                    self.join_queue[guild.id].append(member)
                    continue
                log.warning("Welcome send failed in guild %s: %s", guild.id, exc)
                continue
            except Exception:
                log.exception("Unexpected welcome failure in guild %s", guild.id)
                continue

            if auto_delete_duration and sent_message is not None:
                try:
                    await sent_message.delete(delay=auto_delete_duration)
                except discord.HTTPException:
                    pass
            await asyncio.sleep(2)
        self.processing.discard(guild.id)

