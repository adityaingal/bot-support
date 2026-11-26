"""Regressions for access-control metadata and the application-command gate."""

import os
import sys
import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import discord
from discord import app_commands
from discord.ext import commands

from utils import access_control, owner_bypass
from utils.access_control import (
    _permission_requirements,
    check_command_access,
    check_interaction_access,
)

DEV_ID = 111111111111111111
USER_ID = 222222222222222222
GUILD_OWNER_ID = 333333333333333333


def _run(coro):
    return asyncio.run(coro)


def _has_kick_predicate():
    """A has_permissions(kick=True)-style check with a bool dict in its closure.

    discord.py 2.x validates permission names, so ``kick`` cannot be passed to
    the real decorator; this mirrors the closure shape without that check.
    """
    perms = {"kick": True}

    def predicate(obj):
        permissions = getattr(obj, "permissions", None)
        return all(
            getattr(permissions, name, False) == expected
            for name, expected in perms.items()
        )

    predicate.__name__ = "predicate"
    predicate.__qualname__ = "has_permissions.<locals>.predicate"
    return predicate


class FakeCommand:
    """Minimal prefix/app command stand-in with the attributes the gate reads."""

    def __init__(self, name, checks=(), parent=None):
        self.name = name
        self.qualified_name = name
        self.checks = list(checks)
        self.parent = parent


class FakeCtx:
    def __init__(self, command, *, user_id, guild=True, admin=False, kick=False):
        self.command = command
        self.author = SimpleNamespace(
            id=user_id,
            mention=f"<@{user_id}>",
            avatar=None,
            default_avatar=SimpleNamespace(url="https://example.invalid/avatar.png"),
            guild_permissions=discord.Permissions(
                administrator=admin, kick_members=kick
            ),
        )
        self.guild = SimpleNamespace(owner_id=GUILD_OWNER_ID) if guild else None
        self.channel = SimpleNamespace(id=4242)
        self.invoked_with = "cmd"
        self.bot = SimpleNamespace(get_command=lambda name: None)
        self.sent = []

    async def send(self, *args, **kwargs):
        self.sent.append((args, kwargs))

    async def reply(self, *args, **kwargs):
        self.sent.append((args, kwargs))


class FakeInteraction:
    """Interaction stand-in: no Context semantics, only interaction fields."""

    def __init__(self, command, *, user_id, guild=True, admin=False):
        self.command = command
        self.user = SimpleNamespace(
            id=user_id,
            mention=f"<@{user_id}>",
            avatar=None,
            default_avatar=SimpleNamespace(url="https://example.invalid/avatar.png"),
            guild_permissions=discord.Permissions(administrator=admin),
        )
        self.guild = SimpleNamespace(owner_id=GUILD_OWNER_ID) if guild else None
        self.permissions = discord.Permissions(administrator=admin)
        self.response = SimpleNamespace(send_message=AsyncMock())


class AccessControlRegressionTests(unittest.TestCase):
    def setUp(self):
        self._old_access_ids = access_control.OWNER_IDS
        self._old_bypass_ids = owner_bypass.OWNER_IDS
        access_control.OWNER_IDS = {DEV_ID}
        owner_bypass.OWNER_IDS = {DEV_ID}
        access_control._last_denied.clear()

    def tearDown(self):
        access_control.OWNER_IDS = self._old_access_ids
        owner_bypass.OWNER_IDS = self._old_bypass_ids
        access_control._last_denied.clear()

    # -- metadata detection -------------------------------------------
    def test_permission_requirement_survives_owner_bypass_wrapper(self):
        predicate = _has_kick_predicate()
        cmd = FakeCommand("kick", checks=[predicate])
        self.assertEqual(_permission_requirements(cmd), {"kick": True})

        self.assertEqual(owner_bypass.wrap_command(cmd), 1)
        self.assertIsNot(cmd.checks[0], predicate)
        self.assertIs(cmd.checks[0].__wrapped__, predicate)
        self.assertEqual(_permission_requirements(cmd), {"kick": True})

    def test_real_permission_decorator_survives_wrapping(self):
        @commands.command(name="kickmembers")
        @commands.has_permissions(kick_members=True)
        async def cmd(ctx):
            pass

        self.assertEqual(_permission_requirements(cmd), {"kick_members": True})
        owner_bypass.wrap_command(cmd)
        self.assertEqual(_permission_requirements(cmd), {"kick_members": True})

    def test_subcommand_requirement_survives_wrapping(self):
        @commands.group(name="modtools")
        async def modtools(ctx):
            pass

        @modtools.command(name="kick")
        @commands.has_permissions(kick_members=True)
        async def kick(ctx):
            pass

        owner_bypass.wrap_command(modtools)
        self.assertEqual(
            _permission_requirements(modtools.get_command("kick")),
            {"kick_members": True},
        )

    # -- prefix gate ---------------------------------------------------
    def _gated_command(self):
        cmd = FakeCommand("kick", checks=[_has_kick_predicate()])
        owner_bypass.wrap_command(cmd)
        return cmd

    def test_non_admin_non_owner_denied_after_wrapping(self):
        cmd = self._gated_command()
        ctx = FakeCtx(cmd, user_id=USER_ID, kick=True)  # kick permission alone
        self.assertFalse(_run(check_command_access(ctx)))
        self.assertTrue(getattr(ctx, "_access_denied_replied", False))
        self.assertEqual(len(ctx.sent), 1)
        self.assertIn("Access Denied", ctx.sent[0][1]["embed"].title)

    def test_dev_guild_owner_and_admin_allowed_after_wrapping(self):
        cmd = self._gated_command()
        cases = (
            (DEV_ID, False),
            (GUILD_OWNER_ID, False),
            (USER_ID, True),
        )
        for user_id, admin in cases:
            with self.subTest(user_id=user_id, admin=admin):
                ctx = FakeCtx(cmd, user_id=user_id, admin=admin)
                self.assertTrue(_run(check_command_access(ctx)))
                self.assertEqual(ctx.sent, [])

    def test_open_command_stays_open(self):
        ctx = FakeCtx(FakeCommand("ping"), user_id=USER_ID)
        self.assertTrue(_run(check_command_access(ctx)))
        self.assertEqual(ctx.sent, [])

    # -- application-command gate -------------------------------------
    def _gated_app_command(self):
        @app_commands.command(name="kick")
        @app_commands.checks.has_permissions(kick_members=True)
        async def kick(interaction: discord.Interaction):
            pass

        owner_bypass.wrap_command(kick)
        return kick

    def test_interaction_denial_is_ephemeral_and_marked(self):
        cmd = self._gated_app_command()
        interaction = FakeInteraction(cmd, user_id=USER_ID)

        self.assertFalse(_run(check_interaction_access(interaction)))
        interaction.response.send_message.assert_awaited_once()
        kwargs = interaction.response.send_message.await_args.kwargs
        self.assertTrue(kwargs["ephemeral"])
        self.assertIn("Access Denied", kwargs["embed"].title)
        self.assertTrue(getattr(interaction, "_access_denied_replied", False))

    def test_interaction_dev_guild_owner_and_admin_allowed(self):
        cmd = self._gated_app_command()
        cases = (
            (DEV_ID, False),
            (GUILD_OWNER_ID, False),
            (USER_ID, True),
        )
        for user_id, admin in cases:
            with self.subTest(user_id=user_id, admin=admin):
                interaction = FakeInteraction(cmd, user_id=user_id, admin=admin)
                self.assertTrue(_run(check_interaction_access(interaction)))
                interaction.response.send_message.assert_not_awaited()
                self.assertFalse(
                    getattr(interaction, "_access_denied_replied", False)
                )

    def test_interaction_parent_requirements_and_name_list(self):
        parent = FakeCommand("modtools", checks=[_has_kick_predicate()])
        child = FakeCommand("modtools kick", parent=parent)
        owner_bypass.wrap_command(parent)
        interaction = FakeInteraction(child, user_id=USER_ID)
        self.assertFalse(_run(check_interaction_access(interaction)))
        self.assertTrue(interaction.response.send_message.await_args.kwargs["ephemeral"])

        # No permission check at all, but explicitly listed as privileged.
        named = FakeInteraction(FakeCommand("ticket"), user_id=USER_ID)
        self.assertFalse(_run(check_interaction_access(named)))
        named.response.send_message.assert_awaited_once()

        open_cmd = FakeInteraction(FakeCommand("ping"), user_id=USER_ID)
        self.assertTrue(_run(check_interaction_access(open_cmd)))
        open_cmd.response.send_message.assert_not_awaited()

    def test_interaction_dm_denial_for_privileged_command(self):
        cmd = self._gated_app_command()
        interaction = FakeInteraction(cmd, user_id=USER_ID, guild=False)
        self.assertFalse(_run(check_interaction_access(interaction)))
        kwargs = interaction.response.send_message.await_args.kwargs
        self.assertTrue(kwargs["ephemeral"])
        self.assertIn("server command", kwargs["embed"].description)

    def test_bot_registers_tree_interaction_check(self):
        from core.zyrox import zyrox

        bot = zyrox()
        self.assertEqual(bot.tree.interaction_check, bot._interaction_access_control)

        gate = AsyncMock(return_value=True)
        interaction = FakeInteraction(FakeCommand("ping"), user_id=USER_ID)
        with patch("utils.access_control.check_interaction_access", new=gate):
            self.assertTrue(_run(bot._interaction_access_control(interaction)))
        gate.assert_awaited_once_with(interaction)


if __name__ == "__main__":
    unittest.main()
