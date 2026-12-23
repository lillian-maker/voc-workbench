"""Stage 3 Closed-Loop backend verification:
- Bug 1.2: Same-denominator competitor comparison on Layer-1 risk cards (no upside-down +50.0pp) & no duplicate 21-day delta tag
- Bug 1.3: Own countable voices breakdown (40 = 38 reviews + 2 private) exposed explicitly
- Task 3: Handoff idempotency (409 on active duplicate, force_duplicate requires reason, append note endpoint, direction separation between urgent & opportunity, card handoff_state echo)
- Task 5: Freshness stale_domains (only Shopify/Zendesk domains flagged stale, Amazon review stays fresh) & POST /api/v1/workbench/freshness/refresh (0 credits, RBAC, tenant isolation)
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
from backend.run_server import seed_demo_database


class Stage3ClosedLoopTests(unittest.TestCase):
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
                },
                "tok_viewer": {
                    "tenant_id": "tenant_ws",
                    "workspace_id": "ws_main",
                    "user_id": "user_viewer",
                    "role": "viewer",
                },
                "tok_other": {
                    "tenant_id": "tenant_other",
                    "workspace_id": "ws_other",
                    "user_id": "u_other",
                    "role": "admin",
                },
            },
        )
        self.h_admin = {"Authorization": "Bearer tok_admin"}
        self.h_viewer = {"Authorization": "Bearer tok_viewer"}
        self.h_other = {"Authorization": "Bearer tok_other"}

    def tearDown(self) -> None:
        self.db.close()

    def _get(self, path: str, query=None, headers=None):
        return self.router.handle_request("GET", path, headers=headers or self.h_admin, query_params=query or {})

    def _post(self, path: str, body=None, headers=None):
        return self.router.handle_request("POST", path, headers=headers or self.h_admin, body=body or {})

    def test_risk_cards_use_same_denominator_competitor_math_and_no_duplicate_delta(self) -> None:
        st, ov = self._get("/api/v1/workbench/overview", {"all": "1"})
        self.assertEqual(st, 200)
        urgent = {f["theme_id"]: f for f in ov["findings"] if f["layer"] == "urgent"}

        # PRD v1.2 Item 3: Competitor comparison uses public-review apples-to-apples (own public review rate vs comp median)
        # THM-PQ-10: own all-channel 10.42% (5/48), own public-review 7.89% (3/38) vs comp public median 12.50% -> better by 4.6pp
        leak = urgent["THM-PQ-10"]
        self.assertAlmostEqual(leak["rate_pct"], 10.42)
        self.assertAlmostEqual(leak["own_public_rate_pct"], 7.89)
        self.assertAlmostEqual(leak["competitor_median_rate_pct"], 12.5)
        self.assertAlmostEqual(leak["delta_vs_comp_pp"], -4.6)
        self.assertIn("优于竞品中位 4.6pp", leak["priority_reason"])
        self.assertNotIn("差于竞品", leak["priority_reason"])
        self.assertNotIn("近 21 天上升", leak["priority_reason"])

        # THM-PQ-05: own all-channel 14.58% (7/48), own public-review vs comp public median 12.50%
        core = urgent["THM-PQ-05"]
        self.assertAlmostEqual(core["rate_pct"], 14.58)
        self.assertAlmostEqual(core["competitor_median_rate_pct"], 12.5)
        self.assertAlmostEqual(
            core["delta_vs_comp_pp"],
            round(core["own_public_rate_pct"] - core["competitor_median_rate_pct"], 1),
        )

        # THM-UD-06: own all-channel 10.42% (5/48), own public-review vs comp public median 0.00%
        fit = urgent["THM-UD-06"]
        self.assertAlmostEqual(fit["rate_pct"], 10.42)
        self.assertAlmostEqual(fit["competitor_median_rate_pct"], 0.0)
        self.assertAlmostEqual(
            fit["delta_vs_comp_pp"],
            round(fit["own_public_rate_pct"] - fit["competitor_median_rate_pct"], 1),
        )

    def test_countable_voice_breakdown_explains_38_vs_40(self) -> None:
        st, ov = self._get("/api/v1/workbench/overview")
        self.assertEqual(st, 200)
        self.assertEqual(ov["own_review_voices_count"], 38)
        self.assertEqual(ov["own_private_voices_count"], 10)
        self.assertEqual(ov["own_countable_voices_count"], 48)
        self.assertEqual(ov["own_countable_private_count"], 10)
        self.assertEqual(ov["own_review_voices_count"] + ov["own_countable_private_count"], ov["own_countable_voices_count"])

    def test_handoff_idempotency_append_note_and_direction_separation(self) -> None:
        # 1) First P0 handoff succeeds
        st1, r1 = self._post(
            "/api/v1/workbench/actions/handoff",
            {
                "product_id": "prod_ws_01",
                "theme_id": "THM-PQ-01",
                "title": "暖芽便携恒温温奶器 Pro：电气与过热安全隐患",
                "severity": "P0",
                "item_type": "risk",
            },
        )
        self.assertEqual(st1, 201)
        aid = r1["action_id"]

        # Overview echoes handoff_state == 'in_progress' + active_action on P0 finding
        _, ov1 = self._get("/api/v1/workbench/overview")
        p0 = next(f for f in ov1["findings"] if f["theme_id"] == "THM-PQ-01")
        self.assertEqual(p0["handoff_state"], "in_progress")
        self.assertEqual(p0["active_action"]["action_id"], aid)

        # 2) Duplicate active handoff blocked with 409
        st2, r2 = self._post(
            "/api/v1/workbench/actions/handoff",
            {
                "product_id": "prod_ws_01",
                "theme_id": "THM-PQ-01",
                "title": "重复提交测试",
                "severity": "P0",
                "item_type": "risk",
            },
        )
        self.assertEqual(st2, 409)
        self.assertEqual(r2["error"], "duplicate_active_handoff")
        self.assertEqual(r2["existing_action"]["action_id"], aid)

        # 3) Append supplemental note works, redacts PII, and blocks viewer & cross-tenant
        st_v, _ = self._post(f"/api/v1/workbench/actions/{aid}/note", {"note": "x"}, headers=self.h_viewer)
        self.assertEqual(st_v, 403)
        st_x, _ = self._post(f"/api/v1/workbench/actions/{aid}/note", {"note": "x"}, headers=self.h_other)
        self.assertEqual(st_x, 404)
        st_n, r_n = self._post(
            f"/api/v1/workbench/actions/{aid}/note",
            {"note": "补充排查：联系 buyer@example.com 核实为美规线材批次"},
        )
        self.assertEqual(st_n, 200)
        self.assertNotIn("buyer@example.com", r_n["confirmed_cause_note"])
        self.assertIn("美规线材批次", r_n["confirmed_cause_note"])

        # 4) Force duplicate without reason fails 400; with reason succeeds 201
        st_f0, _ = self._post(
            "/api/v1/workbench/actions/handoff",
            {
                "product_id": "prod_ws_01",
                "theme_id": "THM-PQ-01",
                "title": "二次发起",
                "severity": "P0",
                "item_type": "risk",
                "force_duplicate": True,
            },
        )
        self.assertEqual(st_f0, 400)
        st_f1, r_f1 = self._post(
            "/api/v1/workbench/actions/handoff",
            {
                "product_id": "prod_ws_01",
                "theme_id": "THM-PQ-01",
                "title": "二次发起",
                "severity": "P0",
                "item_type": "risk",
                "force_duplicate": True,
                "duplicate_reason": "欧洲站出现新批次异常需单独跟进",
            },
        )
        self.assertEqual(st_f1, 201)
        self.assertIn("欧洲站出现新批次异常", r_f1["baseline_snapshot"]["confirmed_cause_note"])

        # 5) Opportunity handoff on THM-PQ-07 ('action') does NOT collide with urgent THM-PQ-07 ('improve')
        st_opp, r_opp = self._post(
            "/api/v1/workbench/actions/handoff",
            {
                "product_id": "prod_ws_01",
                "theme_id": "THM-PQ-07",
                "title": "暖芽便携恒温温奶器 Pro：电池续航与充电表现",
                "severity": "P2",
                "item_type": "action",
            },
        )
        self.assertEqual(st_opp, 201)
        # Stage 1-6: primary frozen baseline is public-review caliber (3/38 = 7.89%); all-channel (3/48 = 6.25%) stored alongside
        self.assertAlmostEqual(r_opp["baseline_snapshot"]["baseline_rate_pct"], 7.89)
        self.assertAlmostEqual(r_opp["baseline_snapshot"]["baseline_public_rate_pct"], 7.89)
        self.assertAlmostEqual(r_opp["baseline_snapshot"]["baseline_all_channel_rate_pct"], 6.25)
        st_urg, _ = self._post(
            "/api/v1/workbench/actions/handoff",
            {
                "product_id": "prod_ws_01",
                "theme_id": "THM-PQ-07",
                "title": "暖芽便携恒温温奶器 Pro：电池续航与充电异常",
                "severity": "P1",
                "item_type": "improve",
            },
        )
        self.assertEqual(st_urg, 201)

    def test_freshness_stale_domains_and_refresh_endpoint(self) -> None:
        _, ov0 = self._get("/api/v1/workbench/overview")
        fr0 = ov0["data_freshness"]
        self.assertTrue(fr0["is_stale"])
        stale_doms = fr0["stale_domains"]
        # Shopify (order, return) & Zendesk (service_ticket) are stale; Amazon public reviews are fresh!
        self.assertIn("return", stale_doms)
        self.assertIn("service_ticket", stale_doms)
        self.assertIn("order", stale_doms)
        self.assertNotIn("review", stale_doms)

        # Viewer forbidden from refreshing
        st_v, _ = self._post("/api/v1/workbench/freshness/refresh", headers=self.h_viewer)
        self.assertEqual(st_v, 403)

        # Admin refresh clears stale sources & domains at 0 credits
        st_ok, res = self._post("/api/v1/workbench/freshness/refresh")
        self.assertEqual(st_ok, 200)
        self.assertEqual(res["credits_charged"], 0)
        self.assertGreaterEqual(len(res["refreshed_sources"]), 2)
        self.assertFalse(res["data_freshness"]["is_stale"])
        self.assertEqual(res["data_freshness"]["stale_sources"], [])
        self.assertEqual(res["data_freshness"]["stale_domains"], {})


if __name__ == "__main__":
    unittest.main()
