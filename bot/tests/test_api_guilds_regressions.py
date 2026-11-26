"""Regressions for guild API routes, ticket staff roles and DB path resolution.

Every test works in temporary directories and never opens a live database for
writing.  The ticket schema is read from the real DB read-only and recreated
in an empty temporary database.
"""

import io
import os
import sys
import json
import sqlite3
import zipfile
import pathlib
import tempfile
import unittest
from collections import Counter
from unittest import mock

BOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BOT_DIR)

import aiosqlite

from api import schemas
from api.routes import guilds
from utils import db_backup, db_paths

GUILD_ID = 4242
TICKET_DB = os.path.join(BOT_DIR, "db", "ticket.db")


def _make_db_bytes(marker: str) -> bytes:
    """Return bytes of a valid, distinct SQLite database."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        conn = sqlite3.connect(path)
        try:
            conn.execute("CREATE TABLE marker (value TEXT)")
            conn.execute("INSERT INTO marker (value) VALUES (?)", (marker,))
            conn.commit()
        finally:
            conn.close()
        with open(path, "rb") as f:
            return f.read()
    finally:
        os.unlink(path)


def _create_temp_ticket_db(path: str) -> None:
    """Recreate the live ticket.db table schema in a throwaway database."""
    source = sqlite3.connect(pathlib.Path(TICKET_DB).as_uri() + "?mode=ro", uri=True)
    try:
        statements = [row[0] for row in source.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite_%' AND sql IS NOT NULL"
        )]
    finally:
        source.close()
    destination = sqlite3.connect(path)
    try:
        for statement in statements:
            destination.execute(statement)
        destination.commit()
    finally:
        destination.close()


class RouteRegistrationTests(unittest.TestCase):
    def test_no_duplicate_route_registrations(self):
        registrations = Counter(
            (route.path, method)
            for route in guilds.router.routes
            for method in (getattr(route, "methods", None) or ())
        )
        for path, method in (
            ("/{guild_id}/welcome", "GET"),
            ("/{guild_id}/welcome", "PATCH"),
            ("/{guild_id}/autoreact", "GET"),
        ):
            self.assertEqual(
                registrations[(path, method)], 1,
                f"{method} {path} must be registered exactly once",
            )
        duplicates = [key for key, count in registrations.items() if count > 1]
        self.assertEqual(duplicates, [], "unexpected duplicate API routes")


class TicketStaffRolesTests(unittest.IsolatedAsyncioTestCase):
    """staff_roles must be written to ticket_categories.notified_roles."""

    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "ticket.db")
        _create_temp_ticket_db(self.db_path)
        self.conn = await aiosqlite.connect(self.db_path, check_same_thread=False)
        self.conn.row_factory = aiosqlite.Row
        patcher = mock.patch.object(
            guilds.db_manager, "get_connection", mock.AsyncMock(return_value=self.conn)
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    async def asyncTearDown(self):
        await self.conn.close()
        self.tmp.cleanup()

    async def test_staff_roles_patch_succeeds_and_is_reported(self):
        await self.conn.execute("INSERT INTO guild_configs (guild_id) VALUES (?)", (GUILD_ID,))
        await self.conn.execute(
            "INSERT INTO ticket_categories (guild_id, name, emoji, notified_roles, button_style, discord_category_id) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (GUILD_ID, "Support", None, None, 2, None),
        )
        await self.conn.commit()

        result = await guilds.patch_guild_tickets(
            GUILD_ID, schemas.TicketUpdate(staff_roles=[11, 22])
        )
        self.assertEqual(result["status"], "success")

        config = await guilds.get_guild_tickets(GUILD_ID)
        self.assertEqual(set(config.staff_roles), {11, 22})
        self.assertEqual(config.categories[0].staff_roles, [11, 22])

    async def test_categories_take_precedence_over_staff_roles(self):
        await guilds.patch_guild_tickets(
            GUILD_ID,
            schemas.TicketUpdate(
                staff_roles=[11, 22],
                categories=[
                    schemas.TicketCategory(
                        name="Billing", emoji=None, staff_roles=[33],
                        button_style=2, discord_category_id=None,
                    )
                ],
            ),
        )
        config = await guilds.get_guild_tickets(GUILD_ID)
        self.assertEqual(config.categories[0].staff_roles, [33])
        self.assertEqual(set(config.staff_roles), {33})


class WelcomeEmbedSerializationTests(unittest.IsolatedAsyncioTestCase):
    """The surviving PATCH handler must keep the dead handler's exclude_none behavior."""

    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "welcome.db")
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                "CREATE TABLE welcome (guild_id INTEGER PRIMARY KEY, welcome_type TEXT, "
                "welcome_message TEXT, channel_id TEXT, embed_data TEXT, auto_delete_duration INTEGER)"
            )
            conn.commit()
        finally:
            conn.close()
        real_connect = guilds.aiosqlite.connect
        patcher = mock.patch.object(
            guilds.aiosqlite, "connect",
            side_effect=lambda *args, **kwargs: real_connect(self.db_path, **kwargs),
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    async def asyncTearDown(self):
        self.tmp.cleanup()

    async def test_embed_data_stored_without_null_fields(self):
        await guilds.patch_guild_welcome(
            GUILD_ID,
            schemas.WelcomeUpdate(embed_data=schemas.WelcomeEmbedData(title="Welcome")),
        )
        conn = sqlite3.connect(self.db_path)
        try:
            stored = conn.execute(
                "SELECT embed_data FROM welcome WHERE guild_id = ?", (GUILD_ID,)
            ).fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(json.loads(stored), {"title": "Welcome"})


class ResolveDbPathTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old_bot_dir = db_paths.BOT_DIR
        db_paths.BOT_DIR = self.tmp.name

    def tearDown(self):
        db_paths.BOT_DIR = self._old_bot_dir
        self.tmp.cleanup()

    def test_db_copy_wins_over_legacy_root(self):
        db_dir = os.path.join(self.tmp.name, "db")
        os.makedirs(db_dir)
        root = os.path.join(self.tmp.name, "j2c_data.db")
        canonical = os.path.join(db_dir, "j2c_data.db")
        for path in (root, canonical):
            with open(path, "wb") as f:
                f.write(b"db")
        self.assertEqual(db_paths.resolve_db_path("j2c_data.db"), canonical)

    def test_legacy_root_used_when_it_is_the_only_file(self):
        root = os.path.join(self.tmp.name, "rr.db")
        with open(root, "wb") as f:
            f.write(b"legacy")
        self.assertEqual(db_paths.resolve_db_path("rr.db"), root)

    def test_new_database_uses_existing_db_directory(self):
        db_dir = os.path.join(self.tmp.name, "db")
        os.makedirs(db_dir)
        self.assertEqual(
            db_paths.resolve_db_path("rr.db"), os.path.join(db_dir, "rr.db")
        )


class ApiUsesResolvedDbPathsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.j2c_path = os.path.join(self.tmp.name, "j2c_data.db")
        self.rr_path = os.path.join(self.tmp.name, "rr.db")
        self.requested_names = []

        conn = sqlite3.connect(self.j2c_path)
        try:
            conn.execute(
                "CREATE TABLE guild_setup (guild_id INTEGER PRIMARY KEY, join_channel_id INTEGER, "
                "control_channel_id INTEGER, control_message_id INTEGER, category_id INTEGER)"
            )
            conn.execute(
                "INSERT INTO guild_setup VALUES (?, ?, ?, ?, ?)",
                (GUILD_ID, 111, 222, None, 333),
            )
            conn.commit()
        finally:
            conn.close()

        conn = sqlite3.connect(self.rr_path)
        try:
            conn.execute(
                "CREATE TABLE reaction_roles (guild_id INTEGER, message_id INTEGER, emoji TEXT, role_id INTEGER)"
            )
            conn.execute(
                "CREATE TABLE rr_settings (guild_id INTEGER PRIMARY KEY, dm_enabled INTEGER DEFAULT 1)"
            )
            conn.execute("INSERT INTO rr_settings VALUES (?, ?)", (GUILD_ID, 1))
            conn.execute(
                "INSERT INTO reaction_roles VALUES (?, ?, ?, ?)",
                (GUILD_ID, 555, ":wave:", 777),
            )
            conn.commit()
        finally:
            conn.close()

        self.rr_conn = await aiosqlite.connect(self.rr_path, check_same_thread=False)
        self.rr_conn.row_factory = aiosqlite.Row

        def resolve(filename):
            self.requested_names.append(filename)
            return {"j2c_data.db": self.j2c_path, "rr.db": self.rr_path}[filename]

        async def get_connection(path):
            self.assertEqual(path, self.rr_path)
            return self.rr_conn

        resolve_patcher = mock.patch.object(guilds, "resolve_db_path", side_effect=resolve)
        resolve_patcher.start()
        self.addCleanup(resolve_patcher.stop)
        db_patcher = mock.patch.object(guilds.db_manager, "get_connection", side_effect=get_connection)
        db_patcher.start()
        self.addCleanup(db_patcher.stop)

    async def asyncTearDown(self):
        await self.rr_conn.close()
        self.tmp.cleanup()

    async def test_j2c_api_reads_resolved_path(self):
        config = await guilds.get_guild_j2c(GUILD_ID)
        self.assertEqual(config.join_channel_id, "111")
        self.assertEqual(config.control_channel_id, "222")
        self.assertEqual(config.category_id, "333")
        self.assertIn("j2c_data.db", self.requested_names)

    async def test_rr_api_reads_resolved_path(self):
        config = await guilds.get_guild_rr(GUILD_ID)
        self.assertTrue(config.dm_enabled)
        self.assertEqual(config.roles[0].message_id, "555")
        self.assertIn("rr.db", self.requested_names)


class DbBackupStagingCollisionTests(unittest.TestCase):
    """Root and db/ databases can share a basename during restore."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old_bot_dir = db_backup.BOT_DIR
        db_backup.BOT_DIR = self.tmp.name

    def tearDown(self):
        db_backup.BOT_DIR = self._old_bot_dir
        self.tmp.cleanup()

    def test_same_basename_in_root_and_db_are_both_restored(self):
        root_bytes = _make_db_bytes("root-copy")
        db_bytes = _make_db_bytes("db-copy")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, mode="w") as zf:
            zf.writestr("j2c_data.db", root_bytes)
            zf.writestr("db/j2c_data.db", db_bytes)

        result = db_backup._extract_validated(buf.getvalue())
        self.assertEqual(result["restored"], 2, result)
        with open(os.path.join(self.tmp.name, "j2c_data.db"), "rb") as f:
            self.assertEqual(f.read(), root_bytes)
        with open(os.path.join(self.tmp.name, "db", "j2c_data.db"), "rb") as f:
            self.assertEqual(f.read(), db_bytes)


if __name__ == "__main__":
    unittest.main()
