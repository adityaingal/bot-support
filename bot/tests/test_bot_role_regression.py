"""One bot role only, and no top-role gate for trusted members."""

import asyncio
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import Tools
from cogs.commands.antinuke import (
    SUPREME_ROLE_NAMES,
    pick_supreme_role,
    supreme_roles,
)


def _run(coro):
    return asyncio.run(coro)


def _role(name, position, role_id):
    return SimpleNamespace(name=name, position=position, id=role_id)


class SupremeRoleTests(unittest.TestCase):
    def test_both_brand_names_are_recognised(self):
        self.assertEqual(len(SUPREME_ROLE_NAMES), 2)
        roles = [
            _role("Support Supreme™", 4, 1),
            _role("Support ♡ Supreme™", 9, 2),
            _role("Members", 3, 3),
        ]
        found = supreme_roles(roles)

        self.assertEqual([r.id for r in found], [2, 1])

    def test_no_match_returns_empty(self):
        self.assertEqual(
            supreme_roles([_role("Admin", 5, 1), _role("Members", 2, 2)]), []
        )

    def test_picks_manageable_role_not_the_one_above_bot(self):
        roles = [
            _role("Support Supreme™", 12, 1),   # above bot's top role
            _role("Support ♡ Supreme™", 6, 2),  # manageable
            _role("Members", 2, 3),
        ]
        bot = SimpleNamespace(top_role=_role("Bot Admin", 9, 4))
        role, duplicates = pick_supreme_role(roles, bot)

        self.assertEqual(role.id, 2)
        self.assertEqual([item.id for item in duplicates], [1])

    def test_unmanageable_existing_role_is_reported_not_recreated(self):
        roles = [_role("Support Supreme™", 12, 1)]
        bot = SimpleNamespace(top_role=_role("Bot Admin", 9, 4))
        role, duplicates = pick_supreme_role(roles, bot)

        self.assertIsNone(role)
        self.assertEqual([item.id for item in duplicates], [1])


class TopCheckTests(unittest.TestCase):
    def _ctx(self, *, admin, owner=False):
        avatar = SimpleNamespace(url="https://cdn.example.com/avatar.png")
        author = SimpleNamespace(
            id=10,
            top_role=_role("Member", 1, 1),
            guild_permissions=SimpleNamespace(administrator=admin),
            avatar=avatar,
        )
        guild = SimpleNamespace(
            id=99,
            owner=author if owner else SimpleNamespace(id=999),
            me=SimpleNamespace(top_role=_role("Support ♡ Supreme™", 8, 2)),
        )
        return SimpleNamespace(
            guild=guild,
            author=author,
            command=SimpleNamespace(qualified_name="ban"),
            send=AsyncMock(),
        )

    def test_admin_with_low_role_is_allowed(self):
        predicate = Tools.top_check().predicate
        ctx = self._ctx(admin=True)
        with patch.object(Tools, "is_topcheck_enabled", AsyncMock(return_value=True)):
            self.assertTrue(_run(predicate(ctx)))
        ctx.send.assert_not_called()

    def test_owner_with_low_role_is_allowed(self):
        predicate = Tools.top_check().predicate
        ctx = self._ctx(admin=False, owner=True)
        with patch.object(Tools, "is_topcheck_enabled", AsyncMock(return_value=True)):
            self.assertTrue(_run(predicate(ctx)))
        ctx.send.assert_not_called()

    def test_regular_member_with_low_role_is_still_denied(self):
        predicate = Tools.top_check().predicate
        ctx = self._ctx(admin=False)
        with patch.object(Tools, "is_topcheck_enabled", AsyncMock(return_value=True)):
            self.assertFalse(_run(predicate(ctx)))
        self.assertEqual(ctx.send.await_count, 1)

    def test_topcheck_disabled_stays_open(self):
        predicate = Tools.top_check().predicate
        ctx = self._ctx(admin=False)
        with patch.object(Tools, "is_topcheck_enabled", AsyncMock(return_value=False)):
            self.assertTrue(_run(predicate(ctx)))
        ctx.send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
