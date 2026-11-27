"""The AI command group and chatbot listener must stay removed."""

import json
import os
import unittest

BOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(BOT_DIR)


def _read(relative_path):
    with open(os.path.join(ROOT, relative_path), "r", encoding="utf-8") as handle:
        return handle.read()


class AIRemovalTests(unittest.TestCase):
    def test_ai_cogs_and_database_are_gone(self):
        for relative_path in (
            "bot/cogs/commands/ai.py",
            "bot/cogs/events/ai.py",
            "bot/cogs/zyrox/ai.py",
            "bot/db/ai_data.db",
            "bot/db/ai_data.db-wal",
            "bot/db/ai_data.db-shm",
        ):
            with self.subTest(path=relative_path):
                self.assertFalse(os.path.exists(os.path.join(ROOT, relative_path)))

    def test_no_ai_cog_imports_or_registrations(self):
        source = _read("bot/cogs/__init__.py")
        for token in (
            "from .commands.ai import AI",
            "from .events.ai import AIResponses",
            "from .zyrox.ai import _ai",
            "_safe_add(AI)",
            "_safe_add(_ai)",
            "_safe_add(AIResponses)",
        ):
            with self.subTest(token=token):
                self.assertNotIn(token, source)

    def test_no_ai_help_or_privilege_entries(self):
        access = _read("bot/utils/access_control.py")
        help_source = _read("bot/cogs/commands/help.py")
        emoji = _read("bot/utils/emoji.py")

        for token in ("ai activate", "ai deactivate", "ai database-clear", "ai roleplay-"):
            self.assertNotIn(token, access)
        self.assertNotIn("ZAI", help_source)
        self.assertNotIn("`»` AI", help_source)
        self.assertNotIn('ZAI = ', emoji)

    def test_inventory_has_no_ai_entries(self):
        inventory = json.loads(_read("docs/inventory.json"))
        blob = json.dumps(inventory)
        for token in (
            "commands.ai",
            "events.ai",
            "zyrox.ai",
            "google.generativeai",
            "bot/cogs/commands/ai.py",
            "bot/cogs/events/ai.py",
            "bot/cogs/zyrox/ai.py",
        ):
            with self.subTest(token=token):
                self.assertNotIn(token, blob)

    def test_config_has_no_ai_settings(self):
        config = _read("bot/config.yml").lower()
        for token in (
            "groq",
            "chatbot",
            "model_id",
            "ai_nsfw_content_filter",
            "default_instruction",
            "trigger:",
            "internet_access",
            "max_search_results",
            "smart_mention",
            "max_history",
        ):
            with self.subTest(token=token):
                self.assertNotIn(token, config)


if __name__ == "__main__":
    unittest.main()
