"""Integration tests for the existing greet2 join listener.

Uses temporary databases and fake Discord objects only; no network and no live
bot data are touched.
"""

import asyncio
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import mock

BOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BOT_DIR)

from cogs.events import greet2
from utils import welcome_config as wc

CHANNEL_ID = 1234
GUILD_ID = 7777

SAMPLE = """{
    "message": "Welcome {user} to {SERVER_NAME}!",
    "title": "{server_name}",
    "description": "Member #{server_membercount}",
    "color": "#2f3136",
    "footer_text": "ID {user_id}",
    "footer_icon": "{user_avatar}",
    "author_name": "Team",
    "author_icon": null,
    "thumbnail": "{user_avatar}",
    "image": "https://example.com/welcome.png"
}"""


class FakeSentMessage:
    def __init__(self):
        self.delete_delays = []

    async def delete(self, delay):
        self.delete_delays.append(delay)


class FakeChannel:
    def __init__(self):
        self.sent = []

    async def send(self, content=None, embed=None):
        message = FakeSentMessage()
        self.sent.append((content, embed, message))
        return message


class FakeBot:
    def __init__(self, channel):
        self.channel = channel

    def get_channel(self, channel_id):
        return self.channel if channel_id == CHANNEL_ID else None


def _member():
    now = datetime.now(timezone.utc)
    avatar = SimpleNamespace(url="https://cdn.example.com/avatar.png")
    return SimpleNamespace(
        mention="@tester",
        name="tester",
        id=42,
        display_name="Test",
        avatar=avatar,
        default_avatar=avatar,
        created_at=now,
        joined_at=now,
    )


def _guild():
    return SimpleNamespace(
        id=GUILD_ID,
        name="Test Guild",
        member_count=99,
        icon=None,
    )


class GreetListenerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "welcome.db")
        self.channel = FakeChannel()
        self.cog = greet2.greet(FakeBot(self.channel))
        self.db_patch = mock.patch.object(greet2, "WELCOME_DB", self.db)
        self.db_patch.start()

    def tearDown(self):
        self.db_patch.stop()
        self.tmp.cleanup()

    def _run_queue(self, guild):
        self.cog.join_queue[guild.id] = [_member()]
        self.cog.processing.add(guild.id)
        asyncio.run(self.cog.process_queue(guild))

    def _update_row(self, **values):
        assignments = ", ".join(f"{key} = ?" for key in values)
        conn = sqlite3.connect(self.db)
        try:
            conn.execute(
                f"UPDATE welcome SET {assignments} WHERE guild_id = ?",
                tuple(values.values()) + (GUILD_ID,),
            )
            conn.commit()
        finally:
            conn.close()

    def test_embed_config_sends_and_auto_deletes(self):
        wc.save_config(GUILD_ID, wc.parse_config(SAMPLE), self.db)
        self._update_row(channel_id=CHANNEL_ID, auto_delete_duration=5, enabled=1)

        self._run_queue(_guild())

        self.assertEqual(len(self.channel.sent), 1)
        content, embed, sent = self.channel.sent[0]
        self.assertIn("@tester", content)
        self.assertEqual(embed.title, "Test Guild")
        self.assertEqual(embed.description, "Member #99")
        self.assertEqual(sent.delete_delays, [5])

    def test_disabled_config_does_not_send(self):
        wc.save_config(GUILD_ID, wc.parse_config(SAMPLE), self.db)
        self._update_row(channel_id=CHANNEL_ID, enabled=0)

        self._run_queue(_guild())

        self.assertEqual(self.channel.sent, [])

    def test_legacy_simple_message_still_works(self):
        conn = sqlite3.connect(self.db)
        try:
            conn.execute(
                """CREATE TABLE welcome (
                    guild_id INTEGER PRIMARY KEY, welcome_type TEXT,
                    welcome_message TEXT, channel_id INTEGER,
                    embed_data TEXT, auto_delete_duration INTEGER,
                    enabled INTEGER NOT NULL DEFAULT 1)"""
            )
            conn.execute(
                """INSERT INTO welcome VALUES (?, 'simple', ?, ?, NULL, ?, 1)""",
                (GUILD_ID, "Hi {user} from {server_name}!", CHANNEL_ID, 3),
            )
            conn.commit()
        finally:
            conn.close()

        self._run_queue(_guild())

        self.assertEqual(len(self.channel.sent), 1)
        content, embed, sent = self.channel.sent[0]
        self.assertEqual(content, "Hi @tester from Test Guild!")
        self.assertIsNone(embed)
        self.assertEqual(sent.delete_delays, [3])

    def test_legacy_schema_without_enabled_is_migrated_and_sends(self):
        """A join racing startup migration must still send on a 6-column DB."""
        conn = sqlite3.connect(self.db)
        try:
            conn.execute(
                """CREATE TABLE welcome (
                    guild_id INTEGER PRIMARY KEY, welcome_type TEXT,
                    welcome_message TEXT, channel_id INTEGER,
                    embed_data TEXT, auto_delete_duration INTEGER)"""
            )
            conn.execute(
                """INSERT INTO welcome VALUES (?, 'simple', ?, ?, NULL, NULL)""",
                (GUILD_ID, "Hi {user}!", CHANNEL_ID),
            )
            conn.commit()
        finally:
            conn.close()

        self._run_queue(_guild())

        self.assertEqual(len(self.channel.sent), 1)
        self.assertEqual(self.channel.sent[0][0], "Hi @tester!")
        conn = sqlite3.connect(self.db)
        try:
            columns = [row[1] for row in conn.execute("PRAGMA table_info(welcome)")]
            self.assertIn("enabled", columns)
        finally:
            conn.close()

    def test_embed_type_without_data_does_not_crash_on_autodelete(self):
        conn = sqlite3.connect(self.db)
        try:
            conn.execute(
                """CREATE TABLE welcome (
                    guild_id INTEGER PRIMARY KEY, welcome_type TEXT,
                    welcome_message TEXT, channel_id INTEGER,
                    embed_data TEXT, auto_delete_duration INTEGER,
                    enabled INTEGER NOT NULL DEFAULT 1)"""
            )
            conn.execute(
                """INSERT INTO welcome VALUES (?, 'embed', NULL, ?, NULL, 5, 1)""",
                (GUILD_ID, CHANNEL_ID),
            )
            conn.commit()
        finally:
            conn.close()

        self._run_queue(_guild())

        self.assertEqual(self.channel.sent, [])
        self.assertNotIn(GUILD_ID, self.cog.processing)


if __name__ == "__main__":
    unittest.main()
