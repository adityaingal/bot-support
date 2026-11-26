"""Regression tests for DMs reaching guild-only gateway listeners."""

import asyncio
import sys
import unittest
from pathlib import Path

BOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BOT_DIR))

from discord.ext import commands  # noqa: E402


class _Ctx:
    def __init__(self, guild):
        self.guild = guild


class MusicDmGuardTests(unittest.TestCase):
    def test_dm_is_rejected_with_noprivatemessage(self):
        from cogs.commands.music import Music

        with self.assertRaises(commands.NoPrivateMessage):
            asyncio.run(Music.cog_check(object(), _Ctx(None)))

    def test_guild_is_allowed(self):
        from cogs.commands.music import Music

        self.assertTrue(asyncio.run(Music.cog_check(object(), _Ctx(object()))))


class DmListenerSourceTests(unittest.TestCase):
    # (relative path, listener marker). Each listener reads message.guild.id.
    LISTENERS = {
        "cogs/commands/counting.py": "async def on_message",
        "cogs/commands/customrole.py": "async def on_message",
        "cogs/commands/giveaway.py": "async def GiveawayMessageDelete",
        "cogs/automod/anticaps.py": "async def on_message",
        "cogs/automod/anti_emoji_spam.py": "async def on_message",
        "cogs/automod/anti_invites.py": "async def on_message",
        "cogs/automod/anti_mass_mention.py": "async def on_message",
        "cogs/automod/antispam.py": "async def on_message",
    }

    def test_guild_listeners_ignore_dms_before_reading_guild_id(self):
        for relpath, marker in self.LISTENERS.items():
            with self.subTest(file=relpath):
                source = (BOT_DIR / relpath).read_text(encoding="utf-8")
                start = source.index(marker)
                body = source[start : start + 1200]
                self.assertTrue(
                    "message.guild is None" in body or "not message.guild" in body,
                    f"{relpath} has no DM guard before reading guild data",
                )
                self.assertIn(".guild.id", body)

    def test_help_bot_menu_uses_default_prefix_in_dms(self):
        source = (BOT_DIR / "cogs" / "commands" / "help.py").read_text(encoding="utf-8")
        self.assertIn("if self.context.guild is None:", source)
        self.assertIn('prefix = ">"', source)
        self.assertNotIn(
            'data = await getConfig(self.context.guild.id)\n    prefix = data["prefix"]',
            source,
        )

    def test_command_invoke_error_logs_full_traceback(self):
        source = (BOT_DIR / "cogs" / "events" / "Errors.py").read_text(encoding="utf-8")
        self.assertIn(
            "traceback.print_exception(type(original), original, original.__traceback__)",
            source,
        )


if __name__ == "__main__":
    unittest.main()
