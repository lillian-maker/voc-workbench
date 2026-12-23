"""Batch 1 audit remediation tests: Vine isolation, real return_rate, global slicing,
workflow step-4 & confirm_cause persistence, KPI pulse, and competitor median matrix."""

from __future__ import annotations

import statistics
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.analytics.effect_review import STATUS_CN_MAP
from backend.analytics.workspace_views import build_products_view, filter_voices
from backend.api.server import VocApiRouter
from backend.core.db import Database
from backend.run_server import seed_demo_database


class AuditBatch1Test(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        seed_demo_database(self.db)
        self.router = VocApiRouter(
            self.db,
            {
                "tok_admin": {
                    "tenant_id": "tenant_ws",
                    "workspace_id": "ws_main",
                    "user_id": "user_owner",
                    "role": "admin",
                }
            },
        )
        self.headers = {"Authorization": "Bearer tok_admin"}

    def _get(self, path: str, query_params=None):
        st, res = self.router.handle_request("GET", path, headers=self.headers, query_params=query_params)
        self.assertEqual(st, 200, (path, res))
        return res

    def _post(self, path: str, body=None):
        return self.router.handle_request("POST", path, headers=self.headers, body=body or {})

    def test_vine_excluded_by_default_and_toggleable(self) -> None:
        base_ov = self._get("/api/v1/workbench/overview")
        base_prod = self._get("/api/v1/workbench/products/prod_ws_01")["product"]
        base_total = base_ov["total_voices"]

        # Inject 6 five-star Vine incentivized reviews on prod_ws_01
        with self.db.transaction():
            for i in range(6):
                vid = f"v_vine_test_{i}"
                self.db.execute(
                    """INSERT INTO voices(
                        voice_id, tenant_id, workspace_id, product_id, source_domain,
                        platform, site, country_code, source_lang, locale, occurred_at,
                        rating, is_own_product, is_vine, content_redacted, translated_zh,
                        translated_en, pii_redacted_at, pii_findings_count, dedup_hash
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        vid, "tenant_ws", "ws_main", "prod_ws_01", "review",
                        "amazon", "amazon.com", "US", "en", "en-US", "2026-12-12T10:00:00Z",
                        5, 1, 1, "Vine free sample works wonderfully!", "Vine 免费样品很好用！",
                        "Vine free sample works wonderfully!", "2026-12-12T10:01:00Z", 0, f"h_{vid}",
                    ),
                )
                self.db.execute(
                    """INSERT INTO label_results(
                        label_id, tenant_id, workspace_id, voice_id, theme_id,
                        sentiment, intensity, intent, persona, confidence,
                        label_method, is_countable, model_version, api_route
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        f"lbl_{vid}", "tenant_ws", "ws_main", vid, "THM-PQ-01",
                        "positive", 4, "praise", "parent", 0.92, "model", 1, "v7.5.1", "API1",
                    ),
                )

        # Default (include_vine=False): scores and sample counts MUST NOT be inflated by Vine
        ov_default = self._get("/api/v1/workbench/overview")
        prod_default = self._get("/api/v1/workbench/products/prod_ws_01")["product"]
        self.assertEqual(ov_default["total_voices"], base_total)
        self.assertEqual(ov_default["vine_excluded_count"], 6)
        self.assertEqual(ov_default["available_filters"]["vine_count"], 6)
        self.assertFalse(ov_default["active_filters"]["include_vine"])
        self.assertEqual(prod_default["samples"], base_prod["samples"])
        self.assertEqual(prod_default["avg_rating"], base_prod["avg_rating"])
        self.assertEqual(prod_default["nps_estimate"], base_prod["nps_estimate"])
        self.assertEqual(prod_default["health_score"], base_prod["health_score"])

        # Capability alignment: voc.get_product_health and voc.get_nps_report agree with default Vine exclusion
        st_h, cap_h = self._post("/api/v1/capabilities/voc.get_product_health", {"product_id": "prod_ws_01"})
        st_n, cap_n = self._post("/api/v1/capabilities/voc.get_nps_report", {"product_id": "prod_ws_01"})
        self.assertEqual(st_h, 200)
        self.assertEqual(st_n, 200)
        self.assertEqual(cap_h["health_score"], prod_default["health_score"])
        self.assertEqual(cap_n["calibrated_nps"], prod_default["nps_estimate"])

        # Explicit include_vine=true comparison mode includes the 6 Vine reviews and shifts avg_rating upward
        ov_vine = self._get("/api/v1/workbench/overview", {"include_vine": "true"})
        prod_vine = self._get("/api/v1/workbench/products/prod_ws_01", {"include_vine": "true"})["product"]
        self.assertEqual(ov_vine["total_voices"], base_total + 6)
        self.assertEqual(ov_vine["vine_excluded_count"], 0)
        self.assertTrue(ov_vine["active_filters"]["include_vine"])
        self.assertEqual(prod_vine["samples"], base_prod["samples"] + 6)
        self.assertGreater(prod_vine["avg_rating"], prod_default["avg_rating"])

    def test_real_return_rate_wired_into_health_score(self) -> None:
        # PRD v1.2 Item 2: Without orders rows, return_count > 0 but return_rate_pct MUST be None (never divide by total_voices)
        no_orders = self._get("/api/v1/workbench/products/prod_ws_01")["product"]
        self.assertGreater(no_orders["return_count"], 0)
        self.assertIsNone(no_orders["return_rate_pct"])

        # Once valid orders exist in the physical orders table, return_rate_pct is computed cleanly from orders
        with self.db.transaction():
            for i in range(40):
                self.db.execute(
                    "INSERT INTO orders (order_row_id, tenant_id, workspace_id, product_id, platform, order_id_hash, order_status, ordered_at) "
                    "VALUES (?, 'tenant_ws', 'ws_main', 'prod_ws_01', 'amazon', ?, 'Shipped', '2026-12-01T00:00:00Z')",
                    (f"ordrow_t_{i:02d}", f"ordh_test_{i:02d}"),
                )
        with_returns = self._get("/api/v1/workbench/products/prod_ws_01")["product"]
        self.assertGreater(with_returns["return_count"], 0)
        self.assertIsNotNone(with_returns["return_rate_pct"])
        self.assertGreater(with_returns["return_rate_pct"], 0)

        # Removing all unrated return voices on prod_ws_01 must reduce return_count and lower return_rate_pct
        with self.db.transaction():
            self.db.execute(
                "DELETE FROM label_results WHERE voice_id IN "
                "(SELECT voice_id FROM voices WHERE product_id = 'prod_ws_01' AND source_domain = 'return' AND rating IS NULL)"
            )
            self.db.execute(
                "DELETE FROM voices WHERE product_id = 'prod_ws_01' AND source_domain = 'return' AND rating IS NULL"
            )
        fewer_returns = self._get("/api/v1/workbench/products/prod_ws_01")["product"]
        self.assertLess(fewer_returns["return_count"], with_returns["return_count"])
        self.assertLess(fewer_returns["return_rate_pct"], with_returns["return_rate_pct"])
        self.assertGreaterEqual(fewer_returns["health_score"], with_returns["health_score"])

    def test_global_slicing_filters_and_setup_stage_stability(self) -> None:
        full_ov = self._get("/api/v1/workbench/overview")
        self.assertEqual(sorted(full_ov["available_filters"]["countries"]), ["DE", "JP", "US"])

        # Country filter: DE only
        de_ov = self._get("/api/v1/workbench/overview", {"country": "DE"})
        de_prods = self._get("/api/v1/workbench/products", {"country": "DE"})
        self.assertEqual(de_ov["active_filters"]["country"], "DE")
        self.assertLess(de_ov["total_voices"], full_ov["total_voices"])
        self.assertGreater(de_ov["total_voices"], 0)
        self.assertEqual(
            de_ov["negative_voices"],
            sum(p["negative_count"] for p in de_prods["own_products"] + de_prods["competitor_products"]),
        )

        # Source filter: return only
        ret_ov = self._get("/api/v1/workbench/overview", {"source_domain": "return"})
        self.assertEqual(ret_ov["active_filters"]["source_domain"], "return")
        self.assertGreater(ret_ov["total_voices"], 0)
        self.assertLess(ret_ov["total_voices"], full_ov["total_voices"])

        # Window filter: 15 days vs all
        w15_ov = self._get("/api/v1/workbench/overview", {"window_days": "15"})
        self.assertEqual(w15_ov["active_filters"]["window_days"], 15)
        self.assertGreater(w15_ov["total_voices"], 0)
        self.assertLess(w15_ov["total_voices"], full_ov["total_voices"])

        # Non-matching filter returns 0 voices BUT keeps setup_stage='ready' (never drops back to collecting)
        empty_slice = self._get("/api/v1/workbench/overview", {"country": "FR"})
        self.assertEqual(empty_slice["total_voices"], 0)
        self.assertEqual(empty_slice["setup_stage"], "ready")
        self.assertEqual(empty_slice["findings"], [])

    def test_workflow_step_persistence_and_step4_mapping(self) -> None:
        ov0 = self._get("/api/v1/workbench/overview")
        urgent = [f for f in ov0["findings"] if f["layer"] == "urgent"]
        self.assertGreaterEqual(len(urgent), 2)
        target = urgent[0]
        other = urgent[1]
        self.assertEqual(target["workflow_step"], 1)
        self.assertFalse(target["cause_confirmed"])

        # Step 2: seller confirms cause -> persists across reload for target finding ONLY
        st_evt, evt_res = self._post(
            "/api/v1/workbench/events",
            {
                "event_name": "wb_label_feedback",
                "props": {
                    "claim_id": target["finding_id"],
                    "theme_id": target["theme_id"],
                    "feedback_type": "confirm_cause",
                },
            },
        )
        self.assertEqual(st_evt, 202, evt_res)
        ov1 = self._get("/api/v1/workbench/overview")
        by_id = {f["finding_id"]: f for f in ov1["findings"]}
        self.assertEqual(by_id[target["finding_id"]]["workflow_step"], 2)
        self.assertTrue(by_id[target["finding_id"]]["cause_confirmed"])
        self.assertEqual(by_id[target["finding_id"]]["action_status_cn"], "已确认原因")
        self.assertEqual(by_id[other["finding_id"]]["workflow_step"], 1)
        self.assertFalse(by_id[other["finding_id"]]["cause_confirmed"])

        # Step 3: handoff to Sage App
        st_h, handed = self._post(
            "/api/v1/workbench/actions/handoff",
            {
                "product_id": target["product_id"],
                "theme_id": target["theme_id"],
                "title": f"改良 {target['theme_name']}",
                "severity": "P0",
                "item_type": "risk",
            },
        )
        self.assertEqual(st_h, 201, handed)
        action_id = handed["action_id"]
        ov2 = self._get("/api/v1/workbench/overview")
        f2 = next(f for f in ov2["findings"] if f["finding_id"] == target["finding_id"])
        self.assertEqual(f2["workflow_step"], 3)

        # Step 4: in_progress -> launched (launched_waiting) -> retest (improved / relapsed)
        st_s1, _ = self._post(f"/api/v1/workbench/actions/{action_id}/status", {"app_status": "in_progress"})
        self.assertEqual(st_s1, 200)
        st_s2, _ = self._post(
            f"/api/v1/workbench/actions/{action_id}/status",
            {"app_status": "launched", "launched_at": "2026-12-11T00:00:00Z"},
        )
        self.assertEqual(st_s2, 200)
        ov3 = self._get("/api/v1/workbench/overview")
        f3 = next(f for f in ov3["findings"] if f["finding_id"] == target["finding_id"])
        self.assertEqual(f3["workflow_step"], 4)
        self.assertEqual(f3["action_status_cn"], STATUS_CN_MAP["launched_waiting"])

        st_rt, rt_res = self._post(
            f"/api/v1/workbench/actions/{action_id}/retest",
            {"current_rate": 0.05, "baseline_rate": 0.30, "eval_method": "did"},
        )
        self.assertEqual(st_rt, 200, rt_res)
        self.assertEqual(rt_res["status"], "improved")
        ov4 = self._get("/api/v1/workbench/overview")
        f4 = next(f for f in ov4["findings"] if f["finding_id"] == target["finding_id"])
        self.assertEqual(f4["workflow_step"], 4)
        self.assertEqual(f4["action_status_cn"], STATUS_CN_MAP["improved"])
        self.assertEqual(ov4["kpi_pulse"]["improved_actions_count"], 1)

    def test_kpi_pulse_and_include_all_findings(self) -> None:
        ov_default = self._get("/api/v1/workbench/overview")
        pulse = ov_default["kpi_pulse"]
        self.assertIsNotNone(pulse["own_avg_rating"])
        self.assertIsNotNone(pulse["own_health_score"])
        self.assertIsNotNone(pulse["own_nps_estimate"])
        self.assertIsNotNone(pulse["competitor_nps_median"])
        self.assertEqual(
            pulse["nps_gap_vs_comp"],
            round(pulse["own_nps_estimate"] - pulse["competitor_nps_median"], 1),
        )
        self.assertGreaterEqual(pulse["p0_safety_count"], 1)
        self.assertGreaterEqual(ov_default["all_urgent_count"], 1)

        ov_all = self._get("/api/v1/workbench/overview", {"all": "1"})
        self.assertEqual(
            len(ov_all["findings"]),
            ov_all["all_urgent_count"] + ov_all["all_opportunity_count"],
        )

    def test_competitor_median_and_three_mode_matrix(self) -> None:
        view = self._get("/api/v1/workbench/products")
        matrix = view["matrix"]
        dims = matrix["dimensions"]
        self.assertGreater(len(dims), 0)
        med = matrix["competitor_median"]
        own_row = next(r for r in matrix["rows"] if r["is_own"])
        comp_rows = [r for r in matrix["rows"] if not r["is_own"]]

        checked_any_median = False
        for d in dims:
            tid = d["theme_id"]
            qualifying_comp_neg = [
                r["cells"][tid]["negative_rate_pct"]
                for r in comp_rows
                if not r["cells"][tid].get("insufficient") and not r["cells"][tid].get("empty_reason")
            ]
            if len(qualifying_comp_neg) >= 3 or d.get("is_safety"):
                checked_any_median = True
                self.assertFalse(med[tid]["insufficient"])
                self.assertEqual(med[tid]["competitor_count"], len(comp_rows))
                own_cell = own_row["cells"][tid]
                if not own_cell.get("insufficient") and not own_cell.get("empty_reason"):
                    self.assertIn("positive_rate_pct", own_cell)
                    self.assertIn("mention_rate_pct", own_cell)
                    self.assertEqual(
                        own_cell["delta_vs_comp_neg_pp"],
                        round(round(own_cell["negative_rate_pct"], 1) - round(med[tid]["negative_rate_pct"], 1), 1),
                    )
                    self.assertEqual(
                        own_cell["delta_vs_comp_pos_pp"],
                        round(round(own_cell["positive_rate_pct"], 1) - round(med[tid]["positive_rate_pct"], 1), 1),
                    )
            else:
                self.assertTrue(med[tid]["insufficient"])
                self.assertIn("需 ≥ 3 款", med[tid]["empty_reason"])
        self.assertTrue(checked_any_median, "Seeded demo should have >= 3 qualifying competitors on top dimensions")

        # Verify < 3 competitors yields insufficient benchmark
        small_view = build_products_view(
            [
                {"product_id": "p0", "slot_index": 0, "is_own_product": 1, "platform": "amazon", "site": "amazon.com", "country_code": "US", "external_sku_or_asin": "A0", "title": "Own"},
                {"product_id": "p1", "slot_index": 1, "is_own_product": 0, "platform": "amazon", "site": "amazon.com", "country_code": "US", "external_sku_or_asin": "A1", "title": "Comp1"},
            ],
            [
                {"voice_id": f"v{i}", "product_id": "p1", "rating": 2, "source_domain": "review", "is_vine": 0, "occurred_at": "2026-12-01T00:00:00Z"}
                for i in range(4)
            ],
            [
                {"voice_id": f"v{i}", "theme_id": "THM-PQ-01", "sentiment": "negative", "is_countable": 1, "label_method": "model"}
                for i in range(4)
            ],
            [],
            [],
        )
        self.assertTrue(small_view["matrix"]["competitor_median"]["THM-PQ-01"]["insufficient"])
        self.assertEqual(small_view["matrix"]["competitor_median"]["THM-PQ-01"]["competitor_count"], 1)


if __name__ == "__main__":
    unittest.main()
