"""Regression tests for runtime hardening: readiness, CORS, NaN latency,
admin auth honesty, and cloudbreaker task cleanup."""

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BOT_DIR))

from api.latency import latency_ms
from api.routes import admin as admin_routes
from utils import cloudbreaker


class FakeBot:
    def __init__(self, latency):
        self.latency = latency


class LatencyTests(unittest.TestCase):
    def test_nan_inf_none_and_negative_are_zero(self):
        for value in (float("nan"), float("inf"), float("-inf"), None, "?", -1.0):
            self.assertEqual(latency_ms(FakeBot(value)), 0.0)

    def test_valid_latency_converted_to_ms(self):
        self.assertEqual(latency_ms(FakeBot(0.125)), 125.0)


class ReadinessAndCorsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from api.server import create_app
        cls.TestClient = staticmethod(TestClient)
        cls.create_app = staticmethod(create_app)

    def test_ready_is_503_until_main_marks_it_ready(self):
        app = self.create_app()
        with self.TestClient(app) as client:
            resp = client.get("/ready")
            self.assertEqual(resp.status_code, 503)
            self.assertEqual(resp.json()["status"], "starting")
            app.state.ready = True
            self.assertEqual(client.get("/ready").json()["status"], "ready")
            # Liveness is intentionally independent of readiness.
            self.assertEqual(client.get("/health").status_code, 200)

    def test_cors_only_allows_configured_origins(self):
        env = {
            "DASHBOARD_API_KEY": "unit-test-key",
            "CORS_ORIGINS": "https://dashboard.example.com",
        }
        with patch.dict(os.environ, env):
            with self.TestClient(self.create_app()) as client:
                allowed = client.options(
                    "/api/status",
                    headers={
                        "Origin": "https://dashboard.example.com",
                        "Access-Control-Request-Method": "GET",
                    },
                )
                self.assertEqual(
                    allowed.headers.get("access-control-allow-origin"),
                    "https://dashboard.example.com",
                )
                denied = client.options(
                    "/api/status",
                    headers={
                        "Origin": "https://your-vercel-url-here.vercel.app",
                        "Access-Control-Request-Method": "GET",
                    },
                )
                self.assertNotIn("access-control-allow-origin", denied.headers)


class AdminConfigTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from api.server import create_app
        cls.TestClient = staticmethod(TestClient)
        cls.create_app = staticmethod(create_app)

    def test_admin_ids_no_longer_require_client_supplied_dev_id(self):
        """The old dev_id check was typed into the browser, so it proved nothing."""
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "admin_config.db")
            env = {"DASHBOARD_API_KEY": "unit-test-key"}
            with patch.dict(os.environ, env), patch.object(admin_routes, "CONFIG_DB", db_path):
                with self.TestClient(self.create_app()) as client:
                    resp = client.patch(
                        "/api/v1/admin/config",
                        headers={"Authorization": "Bearer unit-test-key"},
                        json={"admin_ids": ["123", "not-a-snowflake", "456"]},
                    )
                    self.assertEqual(resp.status_code, 200, resp.text)
                    got = client.get(
                        "/api/v1/admin/config",
                        headers={"Authorization": "Bearer unit-test-key"},
                    ).json()
                    self.assertEqual(got["admin_ids"], ["123", "456"])

    def test_admin_routes_still_require_the_key(self):
        with self.TestClient(self.create_app()) as client:
            self.assertEqual(client.get("/api/v1/admin/config").status_code, 401)


class CloudbreakerCleanupTests(unittest.TestCase):
    def test_stop_cancels_probe_and_warmup_tasks(self):
        async def forever():
            await asyncio.sleep(3600)

        async def scenario():
            probe = asyncio.create_task(forever(), name="test:probe")
            warm = asyncio.create_task(forever(), name="test:warm")
            cloudbreaker._probe_task = probe
            cloudbreaker._warm_task = warm
            await cloudbreaker.stop()
            return probe, warm

        probe, warm = asyncio.run(scenario())
        self.assertTrue(probe.done())
        self.assertTrue(warm.done())
        self.assertIsNone(cloudbreaker._probe_task)
        self.assertIsNone(cloudbreaker._warm_task)
        cloudbreaker._reset_for_tests()


if __name__ == "__main__":
    unittest.main()
