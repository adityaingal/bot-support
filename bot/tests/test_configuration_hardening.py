"""Regression tests for external credentials, JSON defaults, and game waits."""

import ast
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

BOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BOT_DIR))

from utils.jsonio import load_json, save_json  # noqa: E402


class CredentialSourceTests(unittest.TestCase):
    LITERAL_ASSIGNMENT = re.compile(
        r"(?i)(?:giphy_api_key|api_key|apikey|client_id|client_secret)"
        r"\s*=\s*['\"][^'\"]+['\"]"
    )

    def test_no_literal_third_party_credentials_in_cogs(self):
        for relpath in ("cogs/commands/fun.py", "cogs/commands/music.py"):
            with self.subTest(file=relpath):
                source = (BOT_DIR / relpath).read_text(encoding="utf-8")
                self.assertIsNone(
                    self.LITERAL_ASSIGNMENT.search(source),
                    f"literal credential assignment remains in {relpath}",
                )

    def test_credentials_are_environment_driven(self):
        fun = (BOT_DIR / "cogs/commands/fun.py").read_text(encoding="utf-8")
        music = (BOT_DIR / "cogs/commands/music.py").read_text(encoding="utf-8")
        example = (BOT_DIR / ".env.example").read_text(encoding="utf-8")

        self.assertIn('os.getenv("GIPHY_API_KEY", "")', fun)
        self.assertIn("if not self.giphy_api_key:", fun)
        self.assertIn('os.getenv("SPOTIFY_CLIENT_ID", "")', music)
        self.assertIn('os.getenv("SPOTIFY_CLIENT_SECRET", "")', music)
        self.assertIn("Spotify credentials are not configured", music)
        for name in ("GIPHY_API_KEY", "SPOTIFY_CLIENT_ID", "SPOTIFY_CLIENT_SECRET"):
            self.assertIn(name, example)

    def test_spotify_failure_does_not_echo_exception_to_discord(self):
        source = (BOT_DIR / "cogs/commands/music.py").read_text(encoding="utf-8")
        self.assertNotIn('f"An error occurred while processing the Spotify link: {e}"', source)
        self.assertIn("_LOG.exception(", source)


class JsonIoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_load_json_creates_missing_file_and_isolates_default(self):
        path = self.root / "jsondb" / "joindm_messages.json"
        default = {"guilds": {}}

        data = load_json(path, default)

        self.assertEqual(data, default)
        data["guilds"]["1"] = "message"
        self.assertNotIn("1", default["guilds"])
        self.assertTrue(path.is_file())
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"guilds": {}})
        self.assertEqual(list((self.root / "jsondb").glob(".jsonio-*")), [])

    def test_save_json_creates_parents_and_replaces_atomically(self):
        path = self.root / "nested" / "birthday_logs.json"

        save_json(path, {"events": []})
        save_json(path, {"events": [1]})

        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"events": [1]})
        self.assertEqual(list(path.parent.glob(".jsonio-*")), [])


class GameLifecycleTests(unittest.TestCase):
    def test_every_wrapper_game_start_has_timeout(self):
        source = (BOT_DIR / "cogs/commands/Games.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        calls = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "start"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "game"
        ]
        self.assertGreaterEqual(len(calls), 11)
        for call in calls:
            with self.subTest(line=call.lineno):
                self.assertTrue(
                    any(keyword.arg == "timeout" for keyword in call.keywords),
                    "game start() is missing an explicit timeout",
                )

    def test_wait_for_delete_has_bounded_default(self):
        source = (BOT_DIR / "games/utils.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        function = next(
            node
            for node in tree.body
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "wait_for_delete"
        )
        timeout_node = next(
            default
            for arg, default in zip(function.args.kwonlyargs, function.args.kw_defaults)
            if arg.arg == "timeout" and default is not None
        )
        self.assertEqual(ast.literal_eval(timeout_node), 300.0)

    def test_typeracer_uses_pillow_10_api(self):
        source = (BOT_DIR / "games/typeracer.py").read_text(encoding="utf-8")
        self.assertIn('hasattr(font, "getbbox")', source)
        self.assertIn("font.getbbox(text)", source)


if __name__ == "__main__":
    unittest.main()
