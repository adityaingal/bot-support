"""Tests for the advanced /greet configuration helpers.

All database work happens in temporary files; the live ``welcome.db`` is never
opened for writing.
"""

import ast
import json
import os
import sqlite3
import sys
import tempfile
import unittest

BOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BOT_DIR)

from utils import welcome_config as wc

SAMPLE_JSON = """{
    "message": "Welcome To {server_name} {user}!",
    "title": "{server_name}",
    "description": "check these out! \u2661",
    "color": null,
    "footer_text": "{server_membercount}",
    "footer_icon": "{user_avatar}",
    "author_name": "IshqCafe \u2022 Community",
    "author_icon": "{user_avatar}",
    "thumbnail": "{user_avatar}",
    "image": "https://example.com/banner.png"
}"""

SAMPLE_JS = """{
    // paste-style config, single quotes and bare keys are allowed
    message: 'Welcome {USER} to {SERVER_NAME}!',
    title: '{server_name}',
    description: 'Hello there,',
    color: 0x2f3136,
    footer_text: '{server_membercount}',
    footer_icon: '{user_avatar}',
    author_name: 'IshqCafe',
    author_icon: null,
    thumbnail: null,
    image: 'https://example.com/{user_id}.png',
}"""


class RegistrationTests(unittest.TestCase):
    """Static checks that we did not introduce duplicate commands/listeners."""

    @staticmethod
    def _decorator_names(path):
        with open(path, "r", encoding="utf-8") as handle:
            tree = ast.parse(handle.read(), filename=path)
        names = []
        for node in ast.walk(tree):
            if not isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)):
                continue
            for decorator in node.decorator_list:
                if not isinstance(decorator, ast.Call):
                    continue
                func = decorator.func
                if isinstance(func, ast.Attribute) and func.attr == "command":
                    for keyword in decorator.keywords:
                        if keyword.arg == "name" and isinstance(keyword.value, ast.Constant):
                            names.append(keyword.value.value)
        return names

    def test_greet_subcommands_are_unique_and_include_new_commands(self):
        path = os.path.join(BOT_DIR, "cogs", "commands", "welcome.py")
        names = self._decorator_names(path)
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue({"upload", "enable", "disable", "reset", "test"} <= set(names))

    def test_only_one_welcome_member_join_listener(self):
        path = os.path.join(BOT_DIR, "cogs", "events", "greet2.py")
        with open(path, "r", encoding="utf-8") as handle:
            source = handle.read()
        self.assertEqual(source.count("async def on_member_join"), 1)


class GreetTestCommandTests(unittest.IsolatedAsyncioTestCase):
    """/greet test reports every setting and sends a preview."""

    GUILD_ID = 5555
    CHANNEL_ID = 4444

    async def asyncSetUp(self):
        from unittest import mock
        from cogs.commands import welcome as welcome_mod

        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "welcome.db")
        self.patch = mock.patch.object(welcome_mod, "WELCOME_DB", self.db)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.addCleanup(self.tmp.cleanup)

        cfg = wc.parse_config(SAMPLE_JS)
        wc.save_config(self.GUILD_ID, cfg, self.db)
        conn = sqlite3.connect(self.db)
        try:
            conn.execute(
                "UPDATE welcome SET channel_id = ?, auto_delete_duration = ?, enabled = ? "
                "WHERE guild_id = ?",
                (self.CHANNEL_ID, 30, 1, self.GUILD_ID),
            )
            conn.commit()
        finally:
            conn.close()

    async def test_test_command_reports_all_settings_and_sends_preview(self):
        from datetime import datetime, timezone
        from types import SimpleNamespace
        from cogs.commands import welcome as welcome_mod

        class Avatar:
            url = "https://cdn.example.com/avatar.png"

        now = datetime.now(timezone.utc)
        author = SimpleNamespace(
            mention="@tester", name="tester", id=42, display_name="Test",
            avatar=Avatar(), default_avatar=Avatar(), created_at=now, joined_at=now,
        )
        guild = SimpleNamespace(
            id=self.GUILD_ID, name="Test Guild", member_count=12, icon=None
        )
        sent_to_invoker = []

        class Ctx:
            interaction = object()

            async def defer(self, **kwargs):
                deferred.append(kwargs)

            async def send(self, **kwargs):
                sent_to_invoker.append(kwargs)

        deferred = []
        ctx = Ctx()
        ctx.guild = guild
        ctx.author = author

        sent_to_channel = []

        class Channel:
            mention = "#general"

            async def send(self, **kwargs):
                sent_to_channel.append(kwargs)

        class Bot:
            def get_channel(self, channel_id):
                return Channel() if channel_id == bot_channel_id else None

        bot_channel_id = self.CHANNEL_ID

        cog = welcome_mod.Welcomer.__new__(welcome_mod.Welcomer)
        cog.bot = Bot()

        await cog.greet_test.callback(cog, ctx)

        self.assertTrue(deferred)
        self.assertTrue(deferred[0]["ephemeral"])
        self.assertEqual(len(sent_to_channel), 1)
        self.assertIn("Test Guild", sent_to_channel[0]["embed"].title)
        self.assertEqual(len(sent_to_invoker), 1)
        embed = sent_to_invoker[0]["embed"]
        names = [field.name for field in embed.fields]
        for expected in ("Server", "Status", "Welcome Channel", "Configuration", "Auto Delete"):
            self.assertIn(expected, names)
        self.assertEqual(embed.title, "Welcome Test")
        self.assertIn("Preview sent", embed.description)


class HybridContextTests(unittest.IsolatedAsyncioTestCase):
    """Hybrid commands get commands.Context, not a nonexistent ApplicationContext."""

    async def test_send_ctx_with_prefix_context(self):
        from cogs.commands.welcome import Welcomer

        calls = []

        class PrefixCtx:
            interaction = None

            async def send(self, **kwargs):
                calls.append(kwargs)

        await Welcomer._send_ctx(PrefixCtx(), content="hi", ephemeral=True)
        self.assertEqual(len(calls), 1)
        self.assertNotIn("ephemeral", calls[0])

    async def test_send_ctx_with_slash_context(self):
        from cogs.commands.welcome import Welcomer

        calls = []

        class SlashCtx:
            interaction = object()

            async def send(self, **kwargs):
                calls.append(kwargs)

        await Welcomer._send_ctx(SlashCtx(), content="hi", ephemeral=True)
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0]["ephemeral"])

    async def test_upload_without_attachment_is_a_clean_message(self):
        from types import SimpleNamespace
        from cogs.commands.welcome import Welcomer

        class FakeLoop:
            def create_task(self, coro):
                coro.close()

        class FakeBot:
            loop = FakeLoop()

        cog = Welcomer(FakeBot())
        sends = []

        class Ctx:
            interaction = object()
            guild = SimpleNamespace(id=1)

            async def defer(self, **kwargs):
                pass

            async def send(self, **kwargs):
                sends.append(kwargs)

        await cog.greet_upload.callback(cog, Ctx(), None)

        self.assertEqual(len(sends), 1)
        self.assertIn("Attach a", sends[0]["content"])
        self.assertTrue(sends[0]["ephemeral"])

    def test_no_invalid_applicationcontext_reference(self):
        path = os.path.join(BOT_DIR, "cogs", "commands", "welcome.py")
        with open(path, "r", encoding="utf-8") as handle:
            source = handle.read()
        code = "\n".join(
            line for line in source.splitlines() if not line.strip().startswith("#")
        )
        self.assertNotIn("ApplicationContext", code)
        self.assertNotIn("ctx.followup", code)


class ParseValidationTests(unittest.TestCase):
    def test_json_sample_parses_and_normalises(self):
        cfg = wc.parse_config(SAMPLE_JSON)
        self.assertEqual(cfg["message"], "Welcome To {server_name} {user}!")
        self.assertEqual(cfg["title"], "{server_name}")
        self.assertIsNone(cfg["color"])
        self.assertEqual(cfg["image"], "https://example.com/banner.png")
        self.assertEqual(set(cfg), set(wc.ALLOWED_FIELDS))

    def test_js_object_literal_is_supported_safely(self):
        cfg = wc.parse_config(SAMPLE_JS)
        self.assertEqual(cfg["color"], "#2F3136")
        self.assertEqual(cfg["message"], "Welcome {USER} to {SERVER_NAME}!")
        self.assertIsNone(cfg["author_icon"])

    def test_javascript_code_is_rejected(self):
        with self.assertRaises(wc.WelcomeConfigError):
            wc.parse_config("{ message: alert('x') }")
        with self.assertRaises(wc.WelcomeConfigError):
            wc.parse_config("{ message: process.exit(1) }")

    def test_invalid_json_is_rejected(self):
        with self.assertRaises(wc.WelcomeConfigError):
            wc.parse_config('{"message": "hi"')

    def test_invalid_url_scheme_is_rejected(self):
        raw = json.dumps({"message": "hi", "image": "javascript:alert(1)"})
        with self.assertRaisesRegex(wc.WelcomeConfigError, "http"):
            wc.parse_config(raw)

    def test_unknown_url_placeholder_is_rejected(self):
        raw = json.dumps({"message": "hi", "image": "{totally_unknown}"})
        with self.assertRaisesRegex(wc.WelcomeConfigError, "unknown placeholder"):
            wc.parse_config(raw)

    def test_invalid_color_is_rejected(self):
        raw = json.dumps({"message": "hi", "color": "not-a-color"})
        with self.assertRaisesRegex(wc.WelcomeConfigError, "color"):
            wc.parse_config(raw)

    def test_oversized_description_is_rejected(self):
        raw = json.dumps({"title": "x", "description": "a" * 4097})
        with self.assertRaisesRegex(wc.WelcomeConfigError, "4096"):
            wc.parse_config(raw)

    def test_unknown_field_is_rejected(self):
        raw = json.dumps({"message": "hi", "typo_field": 1})
        with self.assertRaisesRegex(wc.WelcomeConfigError, "typo_field"):
            wc.parse_config(raw)

    def test_empty_config_is_rejected(self):
        with self.assertRaises(wc.WelcomeConfigError):
            wc.parse_config('{"color": null}')


class PlaceholderTests(unittest.TestCase):
    def test_matching_is_case_insensitive_and_unknown_is_preserved(self):
        values = {"user": "@tester", "server_name": "Test Guild"}
        rendered = wc.format_placeholders(
            "Hi {USER} from {Server_Name}. Unknown: {KEEP_ME}", values
        )
        self.assertEqual(rendered, "Hi @tester from Test Guild. Unknown: {KEEP_ME}")

    def test_placeholder_values_are_built_from_member_and_guild(self):
        class Avatar:
            url = "https://cdn.example.com/avatar.png"

        class Member:
            mention = "@tester"
            name = "tester"
            id = 123
            display_name = "Test"
            avatar = Avatar()
            default_avatar = Avatar()
            created_at = None
            joined_at = None

        class Guild:
            name = "Test Guild"
            id = 999
            member_count = 42
            icon = None

        values = wc.placeholder_values(Member(), Guild())
        self.assertEqual(set(values), set(wc.PLACEHOLDERS))
        self.assertEqual(values["server_membercount"], 42)
        self.assertEqual(
            values["server_icon"], "https://cdn.discordapp.com/embed/avatars/0.png"
        )


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "welcome.db")

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_legacy_row(self):
        conn = sqlite3.connect(self.db)
        try:
            conn.execute(
                """CREATE TABLE welcome (
                    guild_id INTEGER PRIMARY KEY,
                    welcome_type TEXT,
                    welcome_message TEXT,
                    channel_id INTEGER,
                    embed_data TEXT,
                    auto_delete_duration INTEGER
                )"""
            )
            conn.execute(
                """INSERT INTO welcome VALUES (?, ?, ?, ?, ?, ?)""",
                (111, "simple", "Old welcome", 555, None, 30),
            )
            conn.commit()
        finally:
            conn.close()

    def test_schema_migration_preserves_legacy_rows(self):
        self._seed_legacy_row()
        wc.ensure_schema(self.db)
        conn = sqlite3.connect(self.db)
        try:
            columns = [row[1] for row in conn.execute("PRAGMA table_info(welcome)")]
            self.assertIn("enabled", columns)
            row = conn.execute(
                "SELECT welcome_message, channel_id, auto_delete_duration, enabled "
                "FROM welcome WHERE guild_id = ?", (111,)
            ).fetchone()
            self.assertEqual(row, ("Old welcome", 555, 30, 1))
        finally:
            conn.close()

    def test_save_preserves_channel_and_autodelete_and_other_guilds(self):
        self._seed_legacy_row()
        wc.ensure_schema(self.db)
        conn = sqlite3.connect(self.db)
        try:
            conn.execute(
                """INSERT INTO welcome VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (222, "simple", "Other guild", 777, None, None, 1),
            )
            conn.commit()
        finally:
            conn.close()

        cfg = wc.parse_config(SAMPLE_JSON)
        wc.save_config(111, cfg, self.db)

        conn = sqlite3.connect(self.db)
        try:
            row = conn.execute(
                "SELECT welcome_type, welcome_message, channel_id, embed_data, "
                "auto_delete_duration, enabled FROM welcome WHERE guild_id = ?", (111,)
            ).fetchone()
            self.assertEqual(row[0], "embed")
            self.assertEqual(row[1], cfg["message"])
            self.assertEqual(row[2], 555)
            self.assertEqual(json.loads(row[3]), cfg)
            self.assertEqual(row[4], 30)
            self.assertEqual(row[5], 1)

            other = conn.execute(
                "SELECT welcome_message FROM welcome WHERE guild_id = ?", (222,)
            ).fetchone()
            self.assertEqual(other, ("Other guild",))
        finally:
            conn.close()

    def test_set_enabled_only_touches_one_guild(self):
        self._seed_legacy_row()
        self.assertEqual(wc.set_enabled(111, False, self.db), 1)
        conn = sqlite3.connect(self.db)
        try:
            row = conn.execute(
                "SELECT enabled FROM welcome WHERE guild_id = ?", (111,)
            ).fetchone()
            self.assertEqual(row, (0,))
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
