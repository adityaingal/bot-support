"""Regression tests for the `msg`/`say` command."""

import asyncio
import os
import sys
import unittest
from unittest.mock import AsyncMock, MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import discord

from cogs.commands.say import Say


class _Ctx:
    prefix = ">"

    def __init__(self):
        self.sent = []
        self.author = MagicMock(id=1)

    async def send(self, *args, **kwargs):
        self.sent.append((args, kwargs))
        return MagicMock()


class SayTests(unittest.TestCase):
    def _run(self, channel, message="hello"):
        cog = Say(MagicMock())
        ctx = _Ctx()
        asyncio.run(Say.msg.callback(cog, ctx, channel, message=message))
        return ctx

    def test_forbidden_reports_channel_without_unbound_local(self):
        channel = MagicMock()
        channel.name = "general"
        channel.id = 42
        channel.send = AsyncMock(
            side_effect=discord.Forbidden(MagicMock(status=403), "Missing Permissions")
        )

        ctx = self._run(channel)

        self.assertTrue(ctx.sent, "no user-facing response was sent")
        embed = ctx.sent[0][1].get("embed")
        self.assertIsNotNone(embed)
        self.assertIn("Cannot send to #general (42)", embed.description)

    def test_success_reports_destination(self):
        channel = MagicMock()
        channel.name = "general"
        channel.id = 42
        channel.send = AsyncMock()

        ctx = self._run(channel)

        embed = ctx.sent[0][1]["embed"]
        self.assertIn("Message sent to #general (42).", embed.description)

    def test_generic_error_does_not_leak_exception_to_discord(self):
        channel = MagicMock()
        channel.name = "general"
        channel.id = 42
        channel.send = AsyncMock(side_effect=RuntimeError("secret internal detail"))

        ctx = self._run(channel)

        embed = ctx.sent[0][1]["embed"]
        self.assertNotIn("secret internal detail", embed.description)


if __name__ == "__main__":
    unittest.main()
