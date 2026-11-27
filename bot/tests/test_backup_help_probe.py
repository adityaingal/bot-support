"""`help` must not flood the channel with backup developer-only denials."""

import asyncio
import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cogs.commands.backup import developer_only


def _run(coro):
    return asyncio.run(coro)


class _FakeAvatar:
    url = "https://cdn.example.com/avatar.png"


class FakeCtx:
    def __init__(self, *, help_probe=False, invoked_with="backup", help_command=None):
        self.author = SimpleNamespace(id=999999999999999999, display_avatar=_FakeAvatar())
        self.command = SimpleNamespace(qualified_name="backup status")
        self.sent = []
        self.invoked_with = invoked_with
        self.bot = SimpleNamespace(
            get_command=lambda name: help_command if name == "help" else None
        )
        self._help_probe = help_probe
        self._access_denied_replied = False

    async def send(self, *args, **kwargs):
        self.sent.append((args, kwargs))


class BackupHelpProbeTests(unittest.TestCase):
    def test_probe_denies_silently(self):
        ctx = FakeCtx(help_probe=True)
        predicate = developer_only().predicate

        self.assertFalse(_run(predicate(ctx)))
        self.assertEqual(ctx.sent, [])
        self.assertTrue(ctx._access_denied_replied)

    def test_real_invocation_still_sends_one_access_denied(self):
        ctx = FakeCtx()
        predicate = developer_only().predicate

        self.assertFalse(_run(predicate(ctx)))
        self.assertEqual(len(ctx.sent), 1)
        self.assertIn("Access Denied", ctx.sent[0][1]["embed"].title)
        self.assertTrue(ctx._access_denied_replied)

    def test_alias_probe_without_explicit_flag_is_also_silent(self):
        help_command = SimpleNamespace(name="help", aliases=["h"])
        ctx = FakeCtx(invoked_with="h", help_command=help_command)
        predicate = developer_only().predicate

        self.assertFalse(_run(predicate(ctx)))
        self.assertEqual(ctx.sent, [])


if __name__ == "__main__":
    unittest.main()
