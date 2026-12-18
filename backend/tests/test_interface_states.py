"""Data freshness (stale > 48 h) and sample-insufficient matrix cells that back the seller-facing interface states."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.api.server import VocApiRouter
from backend.connectors.workspace_connections import STALE_AFTER_HOURS, build_data_freshness
from backend.core.db import Database
from backend.run_server import seed_demo_database


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


class DataFreshnessTest(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        seed_demo_database(self.db)
        sessions = {
            "admin": {"tenant_id": "tenant_ws", "workspace_id": "ws_main", "user_id": "user_owner", "role": "admin"},
        }
        self.router = VocApiRouter(self.db, sessions)

    def _req(self, method, path):
        return self.router.handle_request(method, path, headers={"Authorization": "Bearer admin"})

    def _set_refreshed(self, connection_id: str, value) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE oauth_connections SET last_refreshed_at = ? WHERE connection_id = ?", (value, connection_id)
            )

    def _set_voice_ingest(self, value: str) -> None:
        with self.db.transaction() as conn:
            conn.execute("UPDATE voices SET created_at = ?", (value,))

    def test_fresh_when_everything_synced_recently(self) -> None:
        now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
        self._set_voice_ingest("2026-12-15 08:00:00")
        for cid in ("conn_shopify", "conn_zendesk"):
            self._set_refreshed(cid, _iso(now - timedelta(hours=3)))
        res = build_data_freshness(self.db, "tenant_ws", "ws_main", now=now)
        self.assertFalse(res["is_stale"])
        self.assertEqual(res["stale_sources"], [])
        self.assertEqual(res["updated_at"], "2026-12-15T08:00:00Z")
        self.assertEqual(res["age_hours"], 4.0)
        self.assertEqual(res["stale_after_hours"], STALE_AFTER_HOURS)

    def test_connected_source_older_than_48_hours_is_stale(self) -> None:
        now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
        self._set_voice_ingest("2026-12-15 08:00:00")
        self._set_refreshed("conn_shopify", _iso(now - timedelta(hours=49)))
        self._set_refreshed("conn_zendesk", _iso(now - timedelta(hours=47)))
        res = build_data_freshness(self.db, "tenant_ws", "ws_main", now=now)
        self.assertTrue(res["is_stale"])
        self.assertEqual([s["platform"] for s in res["stale_sources"]], ["shopify"])
        self.assertEqual(res["stale_sources"][0]["age_hours"], 49.0)
        self.assertEqual(res["stale_sources"][0]["name_cn"], "Shopify 独立站")

    def test_disconnected_sources_never_count_as_stale(self) -> None:
        now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
        self._set_voice_ingest("2026-12-15 08:00:00")
        self._set_refreshed("conn_shopify", "2026-01-01T00:00:00Z")
        self._set_refreshed("conn_zendesk", _iso(now))
        with self.db.transaction() as conn:
            conn.execute("UPDATE oauth_connections SET status = 'disconnected' WHERE connection_id = 'conn_shopify'")
        res = build_data_freshness(self.db, "tenant_ws", "ws_main", now=now)
        self.assertFalse(res["is_stale"])

    def test_old_ingest_alone_marks_workspace_stale(self) -> None:
        now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
        self._set_voice_ingest("2026-12-12 11:00:00")
        for cid in ("conn_shopify", "conn_zendesk"):
            self._set_refreshed(cid, _iso(now))
        res = build_data_freshness(self.db, "tenant_ws", "ws_main", now=now)
        self.assertEqual(res["age_hours"], 73.0)
        self.assertTrue(res["is_stale"])

    def test_missing_refresh_time_on_connected_source_is_stale(self) -> None:
        now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
        self._set_voice_ingest("2026-12-15 08:00:00")
        self._set_refreshed("conn_shopify", None)
        self._set_refreshed("conn_zendesk", _iso(now))
        res = build_data_freshness(self.db, "tenant_ws", "ws_main", now=now)
        self.assertTrue(res["is_stale"])
        self.assertIsNone(res["stale_sources"][0]["age_hours"])

    def test_overview_and_products_expose_freshness(self) -> None:
        for path in ("/api/v1/workbench/overview", "/api/v1/workbench/products"):
            st, res = self._req("GET", path)
            self.assertEqual(st, 200, path)
            fresh = res["data_freshness"]
            self.assertEqual(fresh["stale_after_hours"], 48)
            self.assertIn("is_stale", fresh)
            self.assertIsNotNone(fresh["updated_at"])


class InsufficientSampleCellTest(unittest.TestCase):
    def test_low_sample_cells_keep_quotes_without_a_rate(self) -> None:
        db = Database(":memory:")
        seed_demo_database(db)
        router = VocApiRouter(db, {"admin": {"tenant_id": "tenant_ws", "workspace_id": "ws_main", "user_id": "u", "role": "admin"}})
        auth = {"Authorization": "Bearer admin"}
        _, before = router.handle_request("GET", "/api/v1/workbench/products", headers=auth)
        target = next(
            (row["product_id"], tid)
            for row in before["matrix"]["rows"]
            for tid, c in row["cells"].items()
            if c["samples"] >= 3
        )
        with db.transaction() as conn:
            conn.execute(
                """DELETE FROM label_results WHERE theme_id = ? AND voice_id IN
                   (SELECT voice_id FROM voices WHERE product_id = ?)
                   AND label_id NOT IN (
                       SELECT l.label_id FROM label_results l JOIN voices v ON v.voice_id = l.voice_id
                       WHERE l.theme_id = ? AND v.product_id = ? ORDER BY l.label_id LIMIT 2)""",
                (target[1], target[0], target[1], target[0]),
            )
        _, res = router.handle_request("GET", "/api/v1/workbench/products", headers=auth)
        low = [
            c
            for row in res["matrix"]["rows"]
            for c in row["cells"].values()
            if 0 < c["samples"] < res["matrix"]["min_samples"] and not c.get("is_safety")
        ]
        self.assertTrue(low)
        for cell in low:
            self.assertTrue(cell["insufficient"])
            self.assertEqual(len(cell["quotes"]), cell["samples"])
            self.assertNotIn("negative_rate_pct", cell)
            self.assertNotIn("ci_pct", cell)


if __name__ == "__main__":
    unittest.main()
