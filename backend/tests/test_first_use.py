"""Overview setup stage: what a seller sees before any product or shop is connected."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.api.server import VocApiRouter
from backend.core.db import Database
from backend.run_server import seed_demo_database


class OverviewSetupStageTest(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        seed_demo_database(self.db)
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO tenants(tenant_id, workspace_id, name, subscription_tier) VALUES (?,?,?,?)",
                ("tenant_new", "ws_new", "新卖家", "starter"),
            )
        sessions = {
            "demo": {"tenant_id": "tenant_ws", "workspace_id": "ws_main", "user_id": "user_owner", "role": "admin"},
            "new": {"tenant_id": "tenant_new", "workspace_id": "ws_new", "user_id": "u_new", "role": "admin"},
        }
        self.router = VocApiRouter(self.db, sessions)

    def _overview(self, who: str) -> dict:
        st, body = self.router.handle_request(
            "GET", "/api/v1/workbench/overview", headers={"Authorization": f"Bearer {who}"}
        )
        self.assertEqual(st, 200)
        return body

    def test_new_workspace_is_not_started(self) -> None:
        ov = self._overview("new")
        self.assertEqual(
            (ov["setup_stage"], ov["workspace_name"], ov["connected_sources_count"], ov["total_voices"]),
            ("not_started", "新卖家", 0, 0),
        )

    def test_product_without_voices_is_collecting(self) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                """INSERT INTO monitored_products(product_id, tenant_id, workspace_id, is_own_product, platform,
                   site, country_code, external_sku_or_asin, title) VALUES (?,?,?,?,?,?,?,?,?)""",
                ("prod_new_1", "tenant_new", "ws_new", 1, "amazon", "amazon.com", "US", "B0NEW00001", "新品"),
            )
        self.assertEqual(self._overview("new")["setup_stage"], "collecting")

    def test_shop_connection_without_voices_is_collecting(self) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                """INSERT INTO oauth_connections(connection_id, tenant_id, workspace_id, platform, shop_account_id,
                   kms_token_ref) VALUES (?,?,?,?,?,?)""",
                ("conn_new_1", "tenant_new", "ws_new", "shopify", "shop-new", "kms_ref_new"),
            )
        ov = self._overview("new")
        self.assertEqual((ov["setup_stage"], ov["connected_sources_count"]), ("collecting", 1))

    def test_seeded_workspace_is_ready_and_named(self) -> None:
        ov = self._overview("demo")
        self.assertEqual((ov["setup_stage"], ov["workspace_name"]), ("ready", "WarmSprout"))
        self.assertGreater(ov["connected_sources_count"], 0)

    def test_setup_stage_does_not_leak_other_tenants(self) -> None:
        # The demo tenant has data; the new tenant must still read as empty.
        self.assertEqual(self._overview("demo")["setup_stage"], "ready")
        self.assertEqual(self._overview("new")["setup_stage"], "not_started")

    def test_amazon_card_does_not_claim_synced_reviews_without_data(self) -> None:
        def amazon_note(who: str) -> str:
            st, body = self.router.handle_request(
                "GET", "/api/v1/workbench/connections", headers={"Authorization": f"Bearer {who}"}
            )
            self.assertEqual(st, 200)
            return next(p["note_cn"] for p in body["platforms"] if p["platform"] == "amazon")

        self.assertTrue(amazon_note("new").startswith("添加商品后自动采集公开评论"))
        self.assertTrue(amazon_note("demo").startswith("公开评论已同步"))


if __name__ == "__main__":
    unittest.main()
