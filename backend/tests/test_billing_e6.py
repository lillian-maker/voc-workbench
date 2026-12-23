"""E6 commercialization mechanism tests: subscription tiers, per-report price_catalog billing,
first-report-free entitlement, and zero-charge guarantee on budget breaker or publish failure.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.api.server import VocApiRouter
from backend.core.db import Database
from backend.core.publish_gates import PublishGateError
from backend.reports.engine import (
    BudgetCircuitBreakerError,
    generate_and_publish_report,
    get_price_catalog,
    get_workspace_billing_summary,
    quote_report_billing,
)
from backend.run_server import seed_demo_database


class BillingMechanismE6Test(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        seed_demo_database(self.db)
        with self.db.transaction():
            self.db.execute(
                "INSERT INTO tenants(tenant_id, workspace_id, name, subscription_tier) VALUES (?,?,?,?)",
                ("tenant_b", "ws_b", "Brand B", "starter"),
            )
            self.db.execute(
                "INSERT INTO users(user_id, tenant_id, workspace_id, display_name, email_hash, role) VALUES (?,?,?,?,?,?)",
                ("user_b", "tenant_b", "ws_b", "B Owner", "sha256_b_owner", "admin"),
            )
        self.router = VocApiRouter(
            self.db,
            {
                "tok_a": {"tenant_id": "tenant_ws", "workspace_id": "ws_main", "user_id": "user_owner", "role": "admin"},
                "tok_b": {"tenant_id": "tenant_b", "workspace_id": "ws_b", "user_id": "user_b", "role": "admin"},
            },
        )

    def tearDown(self) -> None:
        self.db.close()

    def _set_catalog_price(self, sku_code: str, credits_price: int, usd_cost_cap: float = 10.0) -> None:
        with self.db.transaction():
            self.db.execute(
                "UPDATE price_catalog SET credits_price = ?, usd_cost_cap = ? WHERE sku_code = ?",
                (credits_price, usd_cost_cap, sku_code),
            )

    def test_default_catalog_has_zero_hardcoded_prices_and_reads_dynamically(self) -> None:
        st, billing = self.router.handle_request(
            "GET", "/api/v1/workbench/billing", headers={"Authorization": "Bearer tok_a"}
        )
        self.assertEqual(st, 200)
        self.assertTrue(billing["pricing_pending_t1"])
        self.assertNotIn("【待确认", billing["pricing_note"])
        self.assertNotIn("T1", billing["pricing_note"])
        self.assertIn("动态读取", billing["pricing_note"])
        self.assertEqual(billing["current_subscription_tier"], "growth")
        self.assertEqual(billing["current_subscription_credits_price"], 0)
        self.assertEqual(len(billing["subscription_tiers"]), 3)
        self.assertEqual(len(billing["report_prices"]), 8)
        self.assertTrue(billing["first_report_free_available"])

        # Updating price_catalog updates subscription and report quotes immediately (zero hardcoded prices)
        self._set_catalog_price("tier_growth", 299, 0.0)
        self._set_catalog_price("report_template_3", 45, 5.0)

        st2, billing2 = self.router.handle_request(
            "GET", "/api/v1/workbench/billing", headers={"Authorization": "Bearer tok_a"}
        )
        self.assertEqual(st2, 200)
        self.assertFalse(billing2["pricing_pending_t1"])
        self.assertEqual(billing2["current_subscription_credits_price"], 299)
        t3 = next(r for r in billing2["report_prices"] if r["template_code"] == 3)
        self.assertEqual(t3["catalog_credits_price"], 45)
        self.assertEqual(t3["effective_credits_price"], 0)  # still first report free
        self.assertTrue(t3["is_first_free"])

    def test_first_report_free_then_subsequent_reports_charge_catalog_price_and_tier_override(self) -> None:
        self._set_catalog_price("report_template_3", 50, 10.0)
        # Also test per-tier SKU override in price_catalog (no hardcoded tier multipliers)
        with self.db.transaction():
            self.db.execute(
                """
                INSERT INTO price_catalog (sku_code, item_category, display_name, credits_price, usd_cost_cap, is_active)
                VALUES ('report_template_3_deep', 'report', 'NPS 深度档', 90, 10.0, 1)
                """
            )

        # 1st published report -> FREE even though catalog is 50
        st1, r1 = self.router.handle_request(
            "POST",
            "/api/v1/workbench/reports/generate",
            headers={"Authorization": "Bearer tok_a"},
            body={"template_code": 3, "tier": "标准"},
        )
        self.assertEqual(st1, 200)
        self.assertTrue(r1["budget"]["is_first_free"])
        self.assertEqual(r1["budget"]["catalog_credits_price"], 50)
        self.assertEqual(r1["budget"]["credits_charged"], 0)

        # Tenant B still has its own first-report-free entitlement (tenant isolation)
        st_b, bill_b = self.router.handle_request(
            "GET", "/api/v1/workbench/billing", headers={"Authorization": "Bearer tok_b"}
        )
        self.assertEqual(st_b, 200)
        self.assertTrue(bill_b["first_report_free_available"])

        # 2nd published report (标准) -> charges 50 from price_catalog
        st2, r2 = self.router.handle_request(
            "POST",
            "/api/v1/workbench/reports/generate",
            headers={"Authorization": "Bearer tok_a"},
            body={"template_code": 3, "tier": "标准"},
        )
        self.assertEqual(st2, 200)
        self.assertFalse(r2["budget"]["is_first_free"])
        self.assertEqual(r2["budget"]["credits_charged"], 50)

        # 3rd published report (深度) -> charges 90 from per-tier price_catalog row
        st3, r3 = self.router.handle_request(
            "POST",
            "/api/v1/workbench/reports/generate",
            headers={"Authorization": "Bearer tok_a"},
            body={"template_code": 3, "tier": "深度"},
        )
        self.assertEqual(st3, 200)
        self.assertFalse(r3["budget"]["is_first_free"])
        self.assertEqual(r3["budget"]["credits_charged"], 90)

        # Billing summary reflects cumulative charged credits = 0 + 50 + 90 = 140
        summary = get_workspace_billing_summary(self.db, "tenant_ws", "ws_main")
        self.assertFalse(summary["first_report_free_available"])
        self.assertEqual(summary["published_reports_count"], 3)
        self.assertEqual(summary["total_credits_charged"], 140)

        # /reports/templates reflects updated effective_credits_price and first-free=False
        st_tpl, tpl_data = self.router.handle_request(
            "GET", "/api/v1/workbench/reports/templates", headers={"Authorization": "Bearer tok_a"}
        )
        self.assertEqual(st_tpl, 200)
        self.assertFalse(tpl_data["first_report_free_available"])
        t3_tpl = next(t for t in tpl_data["templates"] if t["template_code"] == 3)
        std_tier = next(x for x in t3_tpl["tiers"] if x["tier"] == "标准")
        deep_tier = next(x for x in t3_tpl["tiers"] if x["tier"] == "深度")
        self.assertEqual(std_tier["effective_credits_price"], 50)
        self.assertEqual(deep_tier["effective_credits_price"], 90)

    def test_budget_circuit_breaker_never_charges_and_preserves_first_free(self) -> None:
        # Configure non-zero price & tight USD cap so 全量 ($4.20) trips breaker (>= $3.00)
        self._set_catalog_price("report_template_4", 75, 3.0)

        # First attempt trips breaker -> HTTP 402, zero credits charged, first-free still available!
        st, body = self.router.handle_request(
            "POST",
            "/api/v1/workbench/reports/generate",
            headers={"Authorization": "Bearer tok_a"},
            body={"template_code": 4, "tier": "全量"},
        )
        self.assertEqual(st, 402)
        self.assertEqual(body["error"], "budget_circuit_breaker")

        ledgers = self.db.tenant_select("cost_ledger", tenant_id="tenant_ws", workspace_id="ws_main")
        self.assertEqual(len(ledgers), 1)
        self.assertEqual(int(ledgers[0]["circuit_breaker_tripped"]), 1)
        self.assertEqual(int(ledgers[0]["credits_charged"]), 0)

        # Even after first report is already consumed, a tripped breaker on the 2nd report STILL charges 0!
        st_ok, _ = self.router.handle_request(
            "POST",
            "/api/v1/workbench/reports/generate",
            headers={"Authorization": "Bearer tok_a"},
            body={"template_code": 4, "tier": "标准"},
        )
        self.assertEqual(st_ok, 200)
        self.assertFalse(get_workspace_billing_summary(self.db, "tenant_ws", "ws_main")["first_report_free_available"])

        with self.assertRaises(BudgetCircuitBreakerError):
            generate_and_publish_report(
                self.db,
                tenant_id="tenant_ws",
                workspace_id="ws_main",
                template_code=4,
                tier="全量",
                payload={"numerator": 5, "denominator": 40},
            )

        ledgers_after = self.db.tenant_select("cost_ledger", tenant_id="tenant_ws", workspace_id="ws_main")
        tripped_rows = [r for r in ledgers_after if int(r["circuit_breaker_tripped"]) == 1]
        self.assertEqual(len(tripped_rows), 2)
        self.assertTrue(all(int(r["credits_charged"]) == 0 for r in tripped_rows))

    def test_x1_x6_hard_block_refunds_credits_and_preserves_first_free(self) -> None:
        self._set_catalog_price("report_template_2", 60, 10.0)
        # First consume 1st free report so subsequent attempts would normally charge 60
        st1, _ = self.router.handle_request(
            "POST",
            "/api/v1/workbench/reports/generate",
            headers={"Authorization": "Bearer tok_a"},
            body={"template_code": 2, "tier": "标准"},
        )
        self.assertEqual(st1, 200)

        # Now force an X1-X6 HARD_BLOCK (rule_counted_labels > 0) -> must raise PublishGateError & refund to 0
        with self.assertRaises(PublishGateError):
            generate_and_publish_report(
                self.db,
                tenant_id="tenant_ws",
                workspace_id="ws_main",
                template_code=2,
                tier="标准",
                payload={
                    "dataset_stats": {
                        "sample_size": 100,
                        "duplicate_rate": 0.01,
                        "max_time_gap_days": 1.0,
                        "rule_counted_labels": 5,
                        "denominator_mismatch": False,
                    }
                },
            )
        summary = get_workspace_billing_summary(self.db, "tenant_ws", "ws_main")
        self.assertEqual(summary["total_credits_charged"], 0)
        self.assertEqual(summary["published_reports_count"], 1)

        # Also verify quote helper reports pricing_pending_t1 accurately
        q = quote_report_billing(self.db, "tenant_ws", "ws_main", 2, tier="标准")
        self.assertEqual(q["catalog_credits_price"], 60)
        self.assertEqual(q["effective_credits_price"], 60)
        self.assertFalse(q["pricing_pending_t1"])
        self.assertEqual(len(get_price_catalog(self.db, item_category="monitoring_tier")), 3)


if __name__ == "__main__":
    unittest.main()
