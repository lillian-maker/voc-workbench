"""Workbench report catalogue, generation from workspace data, and report reading endpoints."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.api.server import VocApiRouter
from backend.core.db import Database
from backend.run_server import seed_demo_database

_SELLER_FORBIDDEN = ("CR-", "X1-X6", "SSOT", "DIH", "N10", "N11", "N1 ", "MCP", "AGT-", "置信度", "证据", "VOC")


class WorkbenchReportsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        seed_demo_database(self.db)
        self.router = VocApiRouter(
            self.db,
            {
                "tok": {
                    "tenant_id": "tenant_ws",
                    "workspace_id": "ws_main",
                    "user_id": "user_owner",
                    "role": "admin",
                }
            },
        )
        self.h = {"Authorization": "Bearer tok"}

    def _req(self, method: str, path: str, body=None):
        return self.router.handle_request(method, path, headers=self.h, body=body)

    def test_catalogue_tiers_match_generation_outcome(self) -> None:
        st, cat = self._req("GET", "/api/v1/workbench/reports/templates")
        self.assertEqual(st, 200)
        self.assertEqual([t["template_code"] for t in cat["templates"]], list(range(1, 9)))
        for tpl in cat["templates"]:
            for tier in tpl["tiers"]:
                st_gen, _ = self._req(
                    "POST",
                    "/api/v1/workbench/reports/generate",
                    {"template_code": tpl["template_code"], "tier": tier["tier"]},
                )
                self.assertEqual(st_gen == 200, tier["available"], (tpl["template_code"], tier))

    def test_generation_uses_real_workspace_sample(self) -> None:
        # Stage 1-4 (Scheme A): ALL tiers compute competitor median across all valid competitors (up to 10)
        # while Standard tier displays up to 3 competitor details.
        st_std, res_std = self._req("POST", "/api/v1/workbench/reports/generate", {"template_code": 3, "tier": "标准"})
        self.assertEqual(st_std, 200)
        self.assertEqual(res_std["body"]["sections"]["竞品与市场对照"]["有效对标竞品数"], 10)
        self.assertLessEqual(res_std["body"]["sections"]["竞品与市场对照"]["本档展开竞品明细数"], 3)

        st, res = self._req("POST", "/api/v1/workbench/reports/generate", {"template_code": 3, "tier": "全量"})
        self.assertEqual(st, 200)
        self.assertEqual(res["self_check"]["status"], "PASS")
        bench = res["body"]["sections"]["竞品与市场对照"]
        # PRD v1.2 Item 3: Competitor benchmark compares strictly on public reviews (source_domain='review')
        voices = self.db.fetch_one(
            "SELECT COUNT(*) AS c FROM voices WHERE source_domain = 'review' AND rating IS NOT NULL"
        )["c"]
        self.assertEqual(bench["本品样本数"] + bench["竞品样本数"], voices)
        self.assertNotIn("caliber", bench)
        self.assertNotIn("benchmark_stat", bench)
        themes = res["body"]["sections"]["重点主题与原话"]["themes_by_volume"]
        self.assertTrue(themes and all("name_cn" in t for t in themes))

    def test_seller_facing_sections_have_no_internal_codes(self) -> None:
        # Templates 1,2,3,4,5,7 have required data on WarmSprout demo and MUST publish cleanly with 0 forbidden words;
        # Templates 6 (social) and 8 (AI visibility) have no required sources connected and MUST be hard-blocked (422).
        for code in (1, 2, 3, 4, 5, 7):
            st, res = self._req("POST", "/api/v1/workbench/reports/generate", {"template_code": code})
            self.assertEqual(st, 200, (code, res))
            sections = dict(res["body"]["sections"])
            sections["口径与局限声明"] = sections["口径与局限声明"]["disclaimers"]
            text = json.dumps(sections, ensure_ascii=False)
            for word in _SELLER_FORBIDDEN:
                self.assertNotIn(word, text, (code, word))
        for blocked_code in (6, 8):
            stb, _ = self._req("POST", "/api/v1/workbench/reports/generate", {"template_code": blocked_code})
            self.assertEqual(stb, 422, blocked_code)

    def test_missing_source_is_stated_not_hidden(self) -> None:
        # Template 7 has public reviews + private after-sales tickets (PRD 5.6 required sources satisfied):
        # generates a real quality review while transparently stating batch/logistics enhancements are pending.
        st7, res7 = self._req("POST", "/api/v1/workbench/reports/generate", {"template_code": 7})
        self.assertEqual(st7, 200, res7)
        s7 = res7["body"]["sections"]
        self.assertNotIn("暂无结论", s7["结论摘要"]["summary"])
        enh_note = str((s7["重点主题与原话"].get("template_deep_module") or {}).get("enhancement_note") or "")
        self.assertIn("批次", enh_note)
        # Template 8 (AI visibility) lacks required source -> blocked in catalogue AND hard-blocked on generate (422)
        st8, res8 = self._req("POST", "/api/v1/workbench/reports/generate", {"template_code": 8})
        self.assertEqual(st8, 422, res8)

    def test_list_detail_and_errors(self) -> None:
        self._req("POST", "/api/v1/workbench/reports/generate", {"template_code": 2})
        st, lst = self._req("GET", "/api/v1/workbench/reports")
        self.assertEqual(st, 200)
        self.assertEqual(lst["reports"][0]["template_name_cn"], "站点进入与品类扩张报告")
        st, one = self._req("GET", f"/api/v1/workbench/reports/{lst['reports'][0]['report_id']}")
        self.assertEqual(st, 200)
        self.assertEqual(len(one["body"]["sections"]), 6)
        self.assertEqual(self._req("GET", "/api/v1/workbench/reports/missing")[0], 404)
        self.assertEqual(
            self._req("POST", "/api/v1/workbench/reports/generate", {"template_code": 9})[0], 400
        )
        self.assertEqual(
            self._req("POST", "/api/v1/workbench/reports/generate", {"template_code": "x"})[0], 400
        )

    def test_actions_list_reflects_handoff(self) -> None:
        st, ho = self._req(
            "POST",
            "/api/v1/workbench/actions/handoff",
            {"product_id": "prod_ws_01", "title": "密封圈改良", "severity": "P1", "item_type": "improve"},
        )
        self.assertEqual(st, 201)
        st, acts = self._req("GET", "/api/v1/workbench/actions")
        self.assertEqual(st, 200)
        self.assertIn(ho["action_id"], [a["action_id"] for a in acts["actions"]])

    def test_report_appeal_window_and_validation(self) -> None:
        _, res = self._req("POST", "/api/v1/workbench/reports/generate", {"template_code": 3})
        rid = res["report_id"]
        st, ap = self._req(
            "POST", f"/api/v1/workbench/reports/{rid}/appeal", {"reason": "德国站旧批次应剔除，联系 a@b.com"}
        )
        self.assertEqual(st, 201)
        stored = self.db.fetch_one(
            "SELECT reason_redacted FROM report_appeals WHERE appeal_id = ?", (ap["appeal_id"],)
        )
        self.assertNotIn("a@b.com", stored["reason_redacted"])
        self.assertEqual(self._req("POST", f"/api/v1/workbench/reports/{rid}/appeal", {"reason": " "})[0], 400)
        self.assertEqual(self._req("POST", "/api/v1/workbench/reports/missing/appeal", {"reason": "x"})[0], 404)
        self.db.execute(
            "UPDATE reports SET published_at = datetime('now', '-73 hours') WHERE report_id = ?", (rid,)
        )
        st, closed = self._req("POST", f"/api/v1/workbench/reports/{rid}/appeal", {"reason": "late"})
        self.assertEqual(st, 409)
        self.assertEqual(closed["error"], "appeal_window_closed")

    def test_new_endpoints_require_auth(self) -> None:
        for method, path in (
            ("GET", "/api/v1/workbench/reports"),
            ("GET", "/api/v1/workbench/reports/templates"),
            ("GET", "/api/v1/workbench/actions"),
        ):
            st, _ = self.router.handle_request(method, path, headers={})
            self.assertEqual(st, 401, path)

    def test_products_view_lists_own_and_competitors(self) -> None:
        st, res = self._req("GET", "/api/v1/workbench/products")
        self.assertEqual(st, 200)
        self.assertEqual(len(res["own_products"]), 1)
        self.assertEqual(len(res["competitor_products"]), 10)
        own = res["own_products"][0]
        self.assertEqual(own["samples"], 40)
        self.assertIsNotNone(own["health_score"])
        self.assertLessEqual(own["negative_rate_ci_pct"][0], own["negative_rate_pct"])
        matrix = res["matrix"]
        self.assertEqual(len(matrix["rows"]), 11)
        self.assertTrue(matrix["dimensions"])
        for row in matrix["rows"]:
            for cell in row["cells"].values():
                if cell["samples"] < matrix["min_samples"] and not cell.get("is_safety"):
                    self.assertIn("empty_reason", cell)
                else:
                    self.assertNotIn("empty_reason", cell)
                    self.assertTrue(cell["quotes"])
        dumped = json.dumps(res, ensure_ascii=False)
        for word in _SELLER_FORBIDDEN:
            self.assertNotIn(word, dumped)

    def test_rule_labels_never_count_in_product_views(self) -> None:
        _, before = self._req("GET", "/api/v1/workbench/products/prod_ws_01")
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE label_results SET label_method = 'rule', is_countable = 0 WHERE voice_id IN "
                "(SELECT voice_id FROM voices WHERE product_id = 'prod_ws_01' LIMIT 5)"
            )
        _, after = self._req("GET", "/api/v1/workbench/products/prod_ws_01")
        total = lambda d: sum(t["samples"] for t in d["themes"])
        self.assertEqual(total(before) - total(after), 5)

    def test_product_detail_and_missing_product(self) -> None:
        st, res = self._req("GET", "/api/v1/workbench/products/prod_ws_01")
        self.assertEqual(st, 200)
        self.assertEqual(sum(res["rating_distribution"].values()), res["product"]["samples"])
        self.assertTrue(res["themes"])
        self.assertTrue(res["quotes"])
        self.assertEqual(res["nps"]["samples"], 40)
        st, _ = self._req("GET", "/api/v1/workbench/products/prod_nope")
        self.assertEqual(st, 404)

    def test_products_are_tenant_scoped(self) -> None:
        router = VocApiRouter(
            self.db,
            {"other": {"tenant_id": "tenant_other", "workspace_id": "ws_x", "user_id": "u", "role": "admin"}},
        )
        st, res = router.handle_request("GET", "/api/v1/workbench/products", headers={"Authorization": "Bearer other"})
        self.assertEqual(st, 200)
        self.assertEqual(res["own_products"], [])
        st, _ = router.handle_request(
            "GET", "/api/v1/workbench/products/prod_ws_01", headers={"Authorization": "Bearer other"}
        )
        self.assertEqual(st, 404)

    def test_seed_tops_up_older_database(self) -> None:
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM label_results WHERE voice_id LIKE 'v_syn_%'")
            conn.execute("DELETE FROM voices WHERE voice_id LIKE 'v_syn_%'")
        info = seed_demo_database(self.db)
        self.assertFalse(info["seeded"])
        self.assertEqual(info["voices_added"], 156)
        again = seed_demo_database(self.db)
        self.assertEqual(again["voices_added"], 0)
        count = self.db.fetch_one("SELECT COUNT(*) AS n FROM voices")
        self.assertEqual(count["n"], 168)


if __name__ == "__main__":
    unittest.main()
