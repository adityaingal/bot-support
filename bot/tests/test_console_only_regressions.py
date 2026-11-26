"""Regression tests for console-only internal diagnostics and per-guild stats."""

import logging
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BOT_DIR))

from utils import guild_features, stats_config
from utils.logging_setup import _ConsoleFormatter


class ConsoleFormatterTests(unittest.TestCase):
    def test_line_has_timestamp_and_colourised_level(self):
        record = logging.LogRecord(
            "support.test", logging.INFO, __file__, 1, "Bot started successfully", (), None
        )
        line = _ConsoleFormatter().format(record)
        self.assertRegex(line, r"^\[\d{2}:\d{2}:\d{2}\] \[.*INFO.*\] Bot started successfully$")


class StatsConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "stats.db")
        self.patcher = patch.object(stats_config, "DB_PATH", self.db_path)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.tmp.cleanup()

    def test_set_get_and_iterate(self):
        stats_config.set_channels(
            10, server_count_channel_id=101, user_count_channel_id=102, log_channel_id=103
        )
        stats_config.set_channels(20, log_channel_id=201)

        self.assertEqual(
            stats_config.get(10),
            stats_config.StatsConfig(10, 101, 102, 103),
        )
        configured = list(stats_config.iter_configured())
        self.assertEqual(
            configured,
            [
                stats_config.StatsConfig(10, 101, 102, 103),
                stats_config.StatsConfig(20, None, None, 201),
            ],
        )

    def test_omitted_channels_are_cleared(self):
        stats_config.set_channels(10, server_count_channel_id=101)
        stats_config.set_channels(10, user_count_channel_id=102)
        self.assertEqual(
            stats_config.get(10),
            stats_config.StatsConfig(10, None, 102, None),
        )


class FeatureConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "feature_config.db")
        self.patcher = patch.object(guild_features, "DB_PATH", self.db_path)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.tmp.cleanup()

    def test_set_get_and_clear(self):
        guild_features.set_features(
            10, no_prefix_role_id=101, no_prefix_log_channel_id=102,
            bug_report_channel_id=103,
        )
        guild_features.set_features(10, bug_report_channel_id=999)
        self.assertEqual(
            guild_features.get(10),
            guild_features.FeatureConfig(10, None, None, 999),
        )


class ConsoleOnlySourceTests(unittest.TestCase):
    def test_global_hardcoded_channel_ids_are_gone(self):
        source = (BOT_DIR / "CodeX.py").read_text(encoding="utf-8")
        self.assertNotIn("1419729255977189467", source)
        self.assertNotIn("1419729283861184632", source)
        self.assertNotIn("1396794297386532978", source)
        self.assertNotIn("SERVER_COUNT_CHANNEL_ID =", source)
        self.assertNotIn("USER_COUNT_CHANNEL_ID =", source)
        self.assertNotIn("LOG_CHANNEL_ID =", source)

    def test_guild_events_do_not_message_discord(self):
        source = (BOT_DIR / "cogs" / "events" / "on_guild.py").read_text(encoding="utf-8")
        self.assertNotIn(".send(", source)
        self.assertNotIn("client = zyrox()", source)
        self.assertNotIn("1396794297386532978", source)

    def test_autorole_guild_join_does_not_dm_the_adder(self):
        source = (BOT_DIR / "cogs" / "events" / "auto.py").read_text(encoding="utf-8")
        self.assertNotIn("entry.user.send", source)
        self.assertNotIn("Thanks for adding me", source)
        self.assertNotIn("https://.vercel.app", source)

    def test_command_completion_logs_to_console_only(self):
        source = (BOT_DIR / "CodeX.py").read_text(encoding="utf-8")
        block = source.split("async def on_command_completion", 1)[1].split(
            "# --- Utility Commands ---", 1
        )[0]
        self.assertNotIn("webhook", block.lower())
        self.assertIn("log_info(", block)

    def test_cog_hardcoded_guild_and_channel_ids_are_gone(self):
        np_source = (BOT_DIR / "cogs" / "commands" / "np.py").read_text(encoding="utf-8")
        extra_source = (BOT_DIR / "cogs" / "commands" / "extra.py").read_text(encoding="utf-8")
        for source in (np_source, extra_source):
            self.assertNotIn("1401125905677553716", source)
            self.assertNotIn("1401134167873290311", source)
            self.assertNotIn("1396794297386532978", source)
            self.assertNotIn("1396813063642153030", source)
            self.assertNotIn("1406566123234787378", source)
            self.assertNotIn("1406566257070964756", source)

    def test_music_queue_end_is_not_announced_in_discord(self):
        source = (BOT_DIR / "cogs" / "commands" / "music.py").read_text(encoding="utf-8")
        self.assertNotIn("**Queue Ended**", source)
        self.assertNotIn("No suitable track found for autoplay.", source)


if __name__ == "__main__":
    unittest.main()
