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


class MusicJoinQueueTests(unittest.IsolatedAsyncioTestCase):
    """`join` must queue the channel when Lavalink is down."""

    async def test_join_queues_channel_when_node_is_down(self):
        cog = Music.__new__(Music)
        cog._rejoin_queue = {}
        cog.node_state = "disconnected"
        scheduled = []
        cog._schedule_node_connect = lambda **kwargs: scheduled.append(kwargs)
        cog.wait_for_node = self._down

        guild = SimpleNamespace(id=77)
        channel = SimpleNamespace(id=55, guild=guild)
        sends = []

        class Ctx:
            async def send(self, **kwargs):
                sends.append(kwargs)

        ctx = Ctx()
        ctx.author = SimpleNamespace(voice=SimpleNamespace(channel=channel))
        ctx.voice_client = None
        ctx.guild = guild

        await cog.join.callback(cog, ctx)

        self.assertEqual(cog._rejoin_queue, {77: (55, 0)})
        self.assertEqual(scheduled, [{"force": True}])
        self.assertEqual(len(sends), 2)

    async def test_join_clears_queue_after_successful_join(self):
        cog = Music.__new__(Music)
        cog._rejoin_queue = {77: (55, 0)}
        cog.wait_for_node = self._up

        async def fake_join_voice(target):
            return None

        cog.join_voice = fake_join_voice

        guild = SimpleNamespace(id=77)
        channel = SimpleNamespace(id=55, guild=guild)
        sends = []

        class Ctx:
            async def send(self, **kwargs):
                sends.append(kwargs)

        ctx = Ctx()
        ctx.author = SimpleNamespace(voice=SimpleNamespace(channel=channel))
        ctx.voice_client = None
        ctx.guild = guild

        await cog.join.callback(cog, ctx)

        self.assertEqual(cog._rejoin_queue, {})
        self.assertEqual(len(sends), 1)

    async def _down(self, *args, **kwargs):
        return None

    async def _up(self, *args, **kwargs):
        return object()


if __name__ == "__main__":
    unittest.main()
