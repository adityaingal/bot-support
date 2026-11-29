"""Fast Lavalink recovery: parallel probes, standby failover, health watchdog."""

import asyncio
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

BOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BOT_DIR)

from cogs.commands import music as music_module
from cogs.commands.music import Music


class _Node:
    def __init__(self, uri, status, players=None):
        self.uri = uri
        self.status = status
        self.players = players or {}


class _FakePool:
    nodes = {}

    @classmethod
    def get_node(cls, identifier=None):
        for node in cls.nodes.values():
            if node.status is music_module.wavelink.NodeStatus.CONNECTED:
                return node
        raise music_module.wavelink.InvalidNodeException("no connected node")


class ConfigTests(unittest.TestCase):
    def test_reconnect_delay_is_short_and_capped_at_five(self):
        with patch.dict(os.environ, {"LAVALINK_RECONNECT_DELAY": "5"}):
            self.assertEqual(Music._reconnect_delay(), 5.0)
        with patch.dict(os.environ, {"LAVALINK_RECONNECT_DELAY": "bad"}):
            self.assertEqual(Music._reconnect_delay(), 5.0)
        with patch.dict(os.environ, {"LAVALINK_RECONNECT_DELAY": "999"}):
            self.assertEqual(Music._reconnect_delay(), 5.0)
        with patch.dict(os.environ, {"LAVALINK_RECONNECT_DELAY": "2"}):
            self.assertEqual(Music._reconnect_delay(), 2.0)

    def test_no_music_command_has_a_live_cooldown(self):
        for command in Music.__cog_commands__:
            buckets = getattr(command, "_buckets", None)
            self.assertIsNotNone(buckets, command.qualified_name)
            self.assertFalse(buckets.valid, command.qualified_name)

    def test_target_node_count_defaults_to_primary_plus_one_standby(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(Music._target_node_count(), 2)
        with patch.dict(os.environ, {"LAVALINK_STANDBY_NODES": "0"}):
            self.assertEqual(Music._target_node_count(), 1)
        with patch.dict(os.environ, {"LAVALINK_STANDBY_NODES": "9"}):
            self.assertEqual(Music._target_node_count(), 3)

    def test_connected_uris_ignores_dead_nodes(self):
        nodes = {
            "a": _Node("https://live/", music_module.wavelink.NodeStatus.CONNECTED),
            "b": _Node("https://dead", music_module.wavelink.NodeStatus.DISCONNECTED),
        }
        with patch.object(music_module.wavelink, "Pool", _FakePool):
            _FakePool.nodes = nodes
            self.assertEqual(Music._connected_uris(), {"https://live"})


class PreflightTests(unittest.IsolatedAsyncioTestCase):
    async def test_candidates_are_probed_concurrently(self):
        started = []
        gate = asyncio.Event()

        async def slow_probe(uri, password, user_id):
            started.append(uri)
            await gate.wait()
            return None

        candidates = [
            ("one.example", "pw", True, ""),
            ("two.example", "pw", True, ""),
        ]
        with patch.object(Music, "_preflight_ws", slow_probe):
            task = asyncio.create_task(Music._preflight_candidates(candidates, "123"))
            await asyncio.sleep(0.01)
            self.assertEqual(len(started), 2)
            gate.set()
            results = await task

        self.assertEqual([uri for _, uri, _ in results], [
            "https://one.example",
            "https://two.example",
        ])
        self.assertTrue(all(reason is None for _, _, reason in results))


class ConnectNodesTests(unittest.IsolatedAsyncioTestCase):
    async def test_connects_primary_and_one_standby_then_stops(self):
        class FakeNode:
            def __init__(self, *, uri, password, retries, identifier):
                self.uri = uri.rstrip("/")
                self.password = password
                self.retries = retries
                self.identifier = identifier
                self.status = music_module.wavelink.NodeStatus.DISCONNECTED
                self._session = None

            async def close(self, eject=False):
                self.status = music_module.wavelink.NodeStatus.DISCONNECTED
                if eject:
                    FakePool.nodes.pop(self.identifier, None)

        class FakePool:
            nodes = {}

            @classmethod
            async def connect(cls, *, nodes, client, cache_capacity):
                for node in nodes:
                    cls.nodes[node.identifier] = node
                    node.status = music_module.wavelink.NodeStatus.CONNECTED
                return cls.nodes

        class FakeClient:
            lavalink_node = None
            user = SimpleNamespace(id=123)

            async def wait_until_ready(self):
                return None

        async def ready_probe(uri, password, user_id):
            return None

        async def ready_now(node, timeout=15.0):
            return True

        cog = Music.__new__(Music)
        cog.client = FakeClient()
        cog.node_state = ""
        cog._node_connect_task = None
        FakePool.nodes = {}

        with patch.dict(os.environ, {}, clear=True), \
                patch.object(music_module.wavelink, "Pool", FakePool), \
                patch.object(music_module.wavelink, "Node", FakeNode), \
                patch.object(Music, "_preflight_ws", ready_probe), \
                patch.object(Music, "_await_node_ready", staticmethod(ready_now)):
            await cog.connect_nodes()
            self.assertEqual(len(Music._connected_uris()), 2)

        self.assertEqual(len(FakePool.nodes), 2)
        self.assertIsNotNone(cog.client.lavalink_node)
        self.assertTrue(cog.node_state.startswith("connected to 2"))


class HealthWatchdogTests(unittest.IsolatedAsyncioTestCase):
    def _cog(self, *, task_done, last=0.0):
        cog = Music.__new__(Music)
        cog.node_state = ""
        cog._last_health_reconnect = last
        cog._node_connect_task = SimpleNamespace(done=lambda: task_done)
        scheduled = []
        cog._schedule_node_connect = lambda **kwargs: scheduled.append(kwargs)
        return cog, scheduled

    async def test_no_node_and_no_recovery_forces_reconnect(self):
        cog, scheduled = self._cog(task_done=True)
        _FakePool.nodes = {}
        with patch.object(music_module.wavelink, "Pool", _FakePool):
            healthy = await cog._check_lavalink_health()

        self.assertFalse(healthy)
        self.assertEqual(scheduled, [{"force": True}])
        self.assertIn("health check", cog.node_state)

    async def test_existing_recovery_is_left_alone(self):
        cog, scheduled = self._cog(task_done=False)
        _FakePool.nodes = {}
        with patch.object(music_module.wavelink, "Pool", _FakePool):
            healthy = await cog._check_lavalink_health()

        self.assertTrue(healthy)
        self.assertEqual(scheduled, [])

    async def test_live_node_needs_no_reconnect(self):
        cog, scheduled = self._cog(task_done=True)
        _FakePool.nodes = {
            "live": _Node("https://live", music_module.wavelink.NodeStatus.CONNECTED)
        }
        with patch.object(music_module.wavelink, "Pool", _FakePool):
            healthy = await cog._check_lavalink_health()

        self.assertTrue(healthy)
        self.assertEqual(scheduled, [])


class NodeFailoverTests(unittest.IsolatedAsyncioTestCase):
    def _player(self, node, guild_id, channel_id):
        return SimpleNamespace(
            node=node,
            guild=SimpleNamespace(id=guild_id),
            channel=SimpleNamespace(id=channel_id),
        )

    async def test_standby_moves_players_instead_of_queueing_everyone(self):
        dead = _Node("https://dead", music_module.wavelink.NodeStatus.DISCONNECTED)
        standby = _Node("https://standby", music_module.wavelink.NodeStatus.CONNECTED)
        _FakePool.nodes = {"dead": dead, "standby": standby}

        moved = []
        player = self._player(dead, 77, 55)

        async def switch_node(new_node):
            moved.append(new_node)

        player.switch_node = switch_node

        cog = Music.__new__(Music)
        cog._rejoin_queue = {}
        cog.node_state = ""
        scheduled = []
        cog._schedule_node_connect = lambda **kwargs: scheduled.append(kwargs)
        cog.client = SimpleNamespace(voice_clients=[player])

        with patch.object(music_module.wavelink, "Pool", _FakePool):
            await cog.on_wavelink_node_disconnected(SimpleNamespace(node=dead))

        self.assertEqual(moved, [standby])
        self.assertEqual(cog._rejoin_queue, {})
        self.assertEqual(scheduled, [{}])
        self.assertIn("standby node(s) active", cog.node_state)

    async def test_no_standby_queues_sessions_and_forces_reconnect(self):
        dead = _Node("https://dead", music_module.wavelink.NodeStatus.DISCONNECTED)
        _FakePool.nodes = {"dead": dead}

        cog = Music.__new__(Music)
        cog._rejoin_queue = {}
        cog.node_state = ""
        scheduled = []
        cog._schedule_node_connect = lambda **kwargs: scheduled.append(kwargs)
        cog.client = SimpleNamespace(voice_clients=[
            self._player(dead, 77, 55),
            self._player(dead, 88, 66),
        ])

        with patch.object(music_module.wavelink, "Pool", _FakePool):
            await cog.on_wavelink_node_disconnected(SimpleNamespace(node=dead))

        self.assertEqual(cog._rejoin_queue, {77: (55, 0), 88: (66, 0)})
        self.assertEqual(scheduled, [{"force": True}])


class VoiceRestoreTests(unittest.IsolatedAsyncioTestCase):
    async def test_already_connected_player_is_not_disconnected(self):
        cog = Music.__new__(Music)
        guild = SimpleNamespace(id=77, voice_client=None)
        channel = SimpleNamespace(id=55, name="Music", guild=guild)
        player = SimpleNamespace(connected=True, channel=channel, guild=guild)
        guild.voice_client = player

        cog.client = SimpleNamespace(get_channel=lambda _: channel)
        cog._rejoin_queue = {77: (55, 0)}
        cog.clear_stuck_voice = AsyncMock()
        cog.join_voice = AsyncMock()

        await cog.restore_voice_sessions()

        cog.clear_stuck_voice.assert_not_called()
        cog.join_voice.assert_not_called()
        self.assertEqual(cog._rejoin_queue, {})

    async def test_restore_scheduling_is_deduplicated(self):
        cog = Music.__new__(Music)
        cog._restore_task = SimpleNamespace(done=lambda: False)
        cog.client = SimpleNamespace(loop=SimpleNamespace(create_task=AsyncMock()))
        cog._schedule_restore_voice_sessions()
        cog.client.loop.create_task.assert_not_called()


if __name__ == "__main__":
    unittest.main()
