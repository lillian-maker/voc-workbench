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

    def test_parse_amazon_shopify_walmart_and_invalid_links(self) -> None:
        cases = [
            ("https://www.amazon.de/WarmSprout-Pro/dp/B09XYZ1234?ref=abc", "amazon", "amazon.de", "DE", "B09XYZ1234"),
            ("B0ABC12345", "amazon", "amazon.com", "US", "B0ABC12345"),
            ("https://mybrand.myshopify.com/products/portable-bottle-warmer?variant=1", "shopify", "mybrand.myshopify.com", "US", "portable-bottle-warmer"),
            ("https://www.walmart.com/ip/Portable-Milk-Warmer/987654321", "walmart", "walmart.com", "US", "987654321"),
        ]
        for url, plat, site, country, sku in cases:
            st, body = self.router.handle_request(
                "POST",
                "/api/v1/workbench/onboarding/parse",
                headers={"Authorization": "Bearer new"},
                body={"url": url},
            )
            self.assertEqual(st, 200, url)
            p = body["parsed"]
            self.assertEqual((p["platform"], p["site"], p["country_code"], p["sku"]), (plat, site, country, sku))
            self.assertNotIn("confirmation_tag", body["recommendations"])
            self.assertNotIn("【待确认】", str(body["recommendations"]))
            self.assertNotIn("B6", str(body["recommendations"]))

        for bad in ("", "not-a-link", "https://www.amazon.com/s?k=warmer", "https://www.walmart.com/browse/baby", "https://example.com/about"):
            st, body = self.router.handle_request(
                "POST",
                "/api/v1/workbench/onboarding/parse",
                headers={"Authorization": "Bearer new"},
                body={"url": bad},
            )
            self.assertEqual(st, 400, bad)
            self.assertIn("message", body)

    def test_onboarding_submit_transitions_new_workspace_to_collecting_and_saves_goal(self) -> None:
        self.assertEqual(self._overview("new")["setup_stage"], "not_started")
        st, res = self.router.handle_request(
            "POST",
            "/api/v1/workbench/onboarding/submit",
            headers={"Authorization": "Bearer new"},
            body={
                "own_product": {
                    "url": "https://www.amazon.com/dp/B0NEW00099",
                    "title": "新卖家主力温奶器",
                    "category": "母婴喂养",
                },
                "competitors": [
                    {"url": "https://www.amazon.com/dp/B0CMP00001"},
                    {"url": "https://brand-b.myshopify.com/products/travel-warmer"},
                    {"url": "https://www.walmart.com/ip/Travel-Warmer/555666777"},
                ],
                "primary_goal": "returns_service",
                "default_role": "运营",
            },
        )
        self.assertEqual(st, 201, res)
        self.assertEqual(res["own_product"]["slot_index"], 0)
        self.assertEqual(len(res["competitors"]), 3)
        self.assertEqual([c["slot_index"] for c in res["competitors"]], [1, 2, 3])
        self.assertEqual(res["primary_goal"], "returns_service")
        self.assertEqual(res["setup_stage"], "collecting")
        self.assertEqual(res["collection_trigger"]["status"], "queued_pending_dih")
        self.assertTrue(str(res["collection_trigger"].get("job_id", "")).startswith("cjob_"))
        self.assertNotIn("待确认", str(res["collection_trigger"].get("confirmation_tag", "")))

        # Overview now transitions from not_started -> collecting with 4 monitored products & saved goal
        ov = self._overview("new")
        self.assertEqual(ov["setup_stage"], "collecting")
        self.assertEqual(ov["monitored_products_count"], 4)
        self.assertEqual(ov["own_products_count"], 1)
        self.assertEqual(ov["competitor_products_count"], 3)
        self.assertEqual(ov["primary_goal"], "returns_service")
        self.assertEqual(ov["default_role"], "运营")

        # Onboarding progress reflects real review count (0 ready / 4 total)
        st, ob = self.router.handle_request(
            "GET", "/api/v1/workbench/onboarding", headers={"Authorization": "Bearer new"}
        )
        self.assertEqual(st, 200)
        self.assertEqual((ob["ready_products"], ob["total_products"], ob["total_voices"]), (0, 4, 0))

        # Re-parsing recommends the 3 same-category competitors from this workspace (never demo tenant)
        st, parsed = self.router.handle_request(
            "POST",
            "/api/v1/workbench/onboarding/parse",
            headers={"Authorization": "Bearer new"},
            body={"url": "https://www.amazon.com/dp/B0NEW00099", "category": "母婴喂养"},
        )
        self.assertEqual(st, 200)
        rec_skus = [r["sku"] for r in parsed["recommendations"]["recommended"]]
        self.assertEqual(rec_skus, ["B0CMP00001", "travel-warmer", "555666777"])

    def test_viewer_cannot_submit_onboarding(self) -> None:
        router = VocApiRouter(
            self.db,
            {"v": {"tenant_id": "tenant_new", "workspace_id": "ws_new", "user_id": "u_v", "role": "viewer"}},
        )
        st, _ = router.handle_request(
            "POST",
            "/api/v1/workbench/onboarding/submit",
            headers={"Authorization": "Bearer v"},
            body={"own_product": {"url": "B0NEW00099"}, "primary_goal": "safety_rating"},
        )
        self.assertEqual(st, 403)


if __name__ == "__main__":
    unittest.main()
