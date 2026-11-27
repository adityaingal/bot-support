"""Regression test for stale Wavelink track-end events with no player."""

import asyncio
import os
import sys
import unittest
from types import SimpleNamespace

BOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BOT_DIR)

from cogs.commands.music import Music


class MusicTrackEndTests(unittest.IsolatedAsyncioTestCase):
    async def test_none_player_is_ignored_without_touching_channel(self):
        cog = Music.__new__(Music)
        calls = []

        async def fake_on_track_end(payload):
            calls.append(payload)

        cog.on_track_end = fake_on_track_end
        payload = SimpleNamespace(player=None)

        await cog.on_wavelink_track_end(payload)

        self.assertEqual(calls, [])

    async def test_player_without_channel_still_calls_on_track_end(self):
        cog = Music.__new__(Music)

        async def fake_on_track_end(payload):
            calls.append(payload)

        calls = []
        cog.on_track_end = fake_on_track_end

        class FakePlayer:
            channel = None

        payload = SimpleNamespace(player=FakePlayer())

        await cog.on_wavelink_track_end(payload)

        self.assertEqual(calls, [payload])


if __name__ == "__main__":
    unittest.main()
