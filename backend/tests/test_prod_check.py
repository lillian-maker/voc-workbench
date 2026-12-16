"""Production launch readiness tests (F3): config self-check, no dev token in prod, and /api/v1/health."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.api.server import VocApiRouter
from backend.connectors.b4_service import ConnectorConfig, _DEV_DEFAULTS
from backend.core.db import Database
from backend.core.prod_check import main as prod_check_main, run_production_self_check
from backend.core.sso import SessionTokenStore, SsoConfig
from backend.run_server import build_static_tokens, seed_demo_database


class ProductionSelfCheckTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = str(Path(self.tmp.name) / "voc_prod.sqlite3")

    def _valid_prod_env(self) -> dict:
        return {
            "VOC_ENV": "production",
            "VOC_DB_PATH": self.db_path,
            "SAGE_WORKBENCH_SSO_SECRET": "prod_sso_secret_value_alpha_0001_99887766",
            "VOC_KMS_MASTER_KEY": "prod_kms_master_key_bravo_0002_112233",
            "VOC_CONNECTOR_HASH_KEY": "prod_hash_key_charlie_0003_445566",
            "VOC_RELAY_ROUTE_SECRET": "prod_relay_route_delta_0004_778899",
            "VOC_RELAY_INGRESS_SECRET": "prod_relay_ingress_echo_0005_001122",
            "SAGE_LOGIN_URL": "https://app.sage.ai/login?next=customer-voice",
        }

    def test_production_env_disables_dev_token(self) -> None:
        self.assertEqual(build_static_tokens({"VOC_ENV": "production"}), {})
        self.assertEqual(build_static_tokens({"VOC_ENV": "PRODUCTION"}), {})
        self.assertIn("sage_internal_dev_token", build_static_tokens({"VOC_ENV": "development"}))

        db = Database(":memory:")
        db.apply_migrations()
        router = VocApiRouter(
            db,
            SessionTokenStore(db, build_static_tokens({"VOC_ENV": "production"})),
            runtime_env="production",
        )
        status, body = router.handle_request(
            "GET",
            "/api/v1/workbench/overview",
            headers={"Authorization": "Bearer sage_internal_dev_token"},
        )
        self.assertEqual(status, 401)
        self.assertEqual(body["error"], "unauthorized")

    def test_valid_production_env_passes_and_never_leaks_secrets(self) -> None:
        env = self._valid_prod_env()
        report = run_production_self_check(env, check_db=True)
        self.assertTrue(report["ok"], msg=json.dumps(report, ensure_ascii=False))
        self.assertEqual(report["required_passed"], report["required_total"])
        serialized = json.dumps(report, ensure_ascii=False)
        for secret_key in (
            "SAGE_WORKBENCH_SSO_SECRET",
            "VOC_KMS_MASTER_KEY",
            "VOC_CONNECTOR_HASH_KEY",
            "VOC_RELAY_ROUTE_SECRET",
            "VOC_RELAY_INGRESS_SECRET",
        ):
            self.assertNotIn(env[secret_key], serialized)

        buf = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True):
            with redirect_stdout(buf):
                rc = prod_check_main(["--json"])
        self.assertEqual(rc, 0)
        cli_out = buf.getvalue()
        self.assertNotIn(env["SAGE_WORKBENCH_SSO_SECRET"], cli_out)
        self.assertNotIn(env["VOC_KMS_MASTER_KEY"], cli_out)

    def test_rejects_dev_mode_and_missing_or_weak_secrets(self) -> None:
        # Non-production env fails
        env = self._valid_prod_env()
        env["VOC_ENV"] = "development"
        r = run_production_self_check(env, check_db=False)
        self.assertFalse(r["ok"])
        failed = {c["name"] for c in r["checks"] if not c["ok"]}
        self.assertIn("voc_env_production", failed)
        self.assertIn("no_dev_token", failed)

        # Short SSO secret fails
        env = self._valid_prod_env()
        env["SAGE_WORKBENCH_SSO_SECRET"] = "too-short-secret"
        r = run_production_self_check(env, check_db=False)
        self.assertFalse(r["ok"])
        self.assertIn("secret:SAGE_WORKBENCH_SSO_SECRET", {c["name"] for c in r["checks"] if not c["ok"]})

        # Dev default connector key in production is rejected by both ConnectorConfig and prod_check
        env = self._valid_prod_env()
        env["VOC_KMS_MASTER_KEY"] = _DEV_DEFAULTS["VOC_KMS_MASTER_KEY"]
        self.assertIsNone(ConnectorConfig.from_env(env))
        r = run_production_self_check(env, check_db=False)
        self.assertFalse(r["ok"])
        failed = {c["name"] for c in r["checks"] if not c["ok"]}
        self.assertIn("secret:VOC_KMS_MASTER_KEY", failed)
        self.assertIn("connector_config_ready", failed)

        # Reused key across two distinct secret variables fails
        env = self._valid_prod_env()
        env["VOC_RELAY_INGRESS_SECRET"] = env["VOC_RELAY_ROUTE_SECRET"]
        r = run_production_self_check(env, check_db=False)
        self.assertFalse(r["ok"])
        self.assertIn("secret:VOC_RELAY_INGRESS_SECRET", {c["name"] for c in r["checks"] if not c["ok"]})

    def test_rejects_memory_or_dev_db_path_and_returns_nonzero_cli(self) -> None:
        for bad_path in ("", ":memory:", "/tmp/voc_workbench_dev.sqlite3"):
            env = self._valid_prod_env()
            env["VOC_DB_PATH"] = bad_path
            r = run_production_self_check(env, check_db=False)
            self.assertFalse(r["ok"])
            self.assertIn("db_path", {c["name"] for c in r["checks"] if not c["ok"]})

        buf = io.StringIO()
        bad_env = {"VOC_ENV": "development"}
        with mock.patch.dict(os.environ, bad_env, clear=True):
            with redirect_stdout(buf):
                rc = prod_check_main(["--skip-db"])
        self.assertEqual(rc, 1)
        self.assertIn("RESULT: FAILED", buf.getvalue())


class HealthEndpointTest(unittest.TestCase):
    def test_health_endpoint_accessible_without_auth_and_exposes_no_tenant_or_secret(self) -> None:
        db = Database(":memory:")
        seed_demo_database(db)
        env = {
            "VOC_ENV": "production",
            "VOC_KMS_MASTER_KEY": "prod_kms_master_key_bravo_0002_112233",
            "VOC_CONNECTOR_HASH_KEY": "prod_hash_key_charlie_0003_445566",
            "VOC_RELAY_ROUTE_SECRET": "prod_relay_route_delta_0004_778899",
            "VOC_RELAY_INGRESS_SECRET": "prod_relay_ingress_echo_0005_001122",
        }
        router = VocApiRouter(
            db,
            SessionTokenStore(db, build_static_tokens({"VOC_ENV": "production"})),
            sso_config=SsoConfig(secret=b"prod_sso_secret_value_alpha_0001_99887766"),
            connector_config=ConnectorConfig.from_env(env),
            runtime_env="production",
        )
        status, body = router.handle_request("GET", "/api/v1/health")
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["env"], "production")
        self.assertTrue(body["db_ok"])
        self.assertFalse(body["dev_token_enabled"])
        self.assertTrue(body["sso_configured"])
        self.assertTrue(body["connectors_configured"])
        self.assertEqual(body["missing_tables"], [])

        serialized = json.dumps(body, ensure_ascii=False)
        for forbidden in ("WarmSprout", "tenant_ws", "prod_ws_01", "prod_sso_secret", "prod_kms_master"):
            self.assertNotIn(forbidden, serialized)

    def test_health_degrades_if_prod_accidentally_has_dev_token_or_missing_tables(self) -> None:
        db = Database(":memory:")
        # Unmigrated empty DB -> 503 degraded
        router_empty = VocApiRouter(db, SessionTokenStore(db, {}), runtime_env="production")
        st_empty, body_empty = router_empty.handle_request("GET", "/api/v1/health")
        self.assertEqual(st_empty, 503)
        self.assertEqual(body_empty["status"], "degraded")
        self.assertFalse(body_empty["db_ok"])

        # Migrated DB but dev token mistakenly injected into production -> 503 degraded
        db.apply_migrations()
        router_bad = VocApiRouter(
            db,
            SessionTokenStore(db, build_static_tokens({"VOC_ENV": "development"})),
            runtime_env="production",
        )
        st_bad, body_bad = router_bad.handle_request("GET", "/api/v1/health")
        self.assertEqual(st_bad, 503)
        self.assertEqual(body_bad["status"], "degraded")
        self.assertTrue(body_bad["dev_token_enabled"])


if __name__ == "__main__":
    unittest.main()
