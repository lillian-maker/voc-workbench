"""Unit tests for Full Product-Structure Closure (Modules A-E) backend support."""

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


class FullClosureBackendTest(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        seed_demo_database(self.db)
        self.router = VocApiRouter(
            self.db,
            {
                "tok_owner": {
                    "tenant_id": "tenant_ws",
                    "workspace_id": "ws_main",
                    "user_id": "user_owner",
                    "role": "admin",
                }
            },
        )
        self.hdrs = {"Authorization": "Bearer tok_owner"}

    def _get(self, path: str, query=None):
        st, body = self.router.handle_request("GET", path, headers=self.hdrs, query_params=query or {})
        return st, body

    def _post(self, path: str, body=None):
        st, out = self.router.handle_request("POST", path, headers=self.hdrs, body=body or {})
        return st, out

    def test_products_matrix_exposes_positive_labels_and_same_denominator_gaps(self) -> None:
        st, data = self._get("/api/v1/workbench/products")
        self.assertEqual(st, 200)
        dims = data["matrix"]["dimensions"]
        self.assertTrue(len(dims) >= 3)
        for d in dims:
            self.assertIn("positive_label", d)
            self.assertIn("is_safety", d)
            self.assertIn("handoff_target_risk", d)
            self.assertIn("handoff_target_opp", d)
            # Zero negative stems in positive_label
            for bad in ("异常", "失效", "隐患", "破损", "渗漏", "故障"):
                self.assertNotIn(bad, d["positive_label"], f"Negative stem leaked in {d}")

        st_d, detail = self._get("/api/v1/workbench/products/prod_ws_01")
        self.assertEqual(st_d, 200)
        for t in detail["themes"]:
            self.assertIn("positive_label", t)
            for bad in ("异常", "失效", "隐患", "破损", "渗漏", "故障"):
                self.assertNotIn(bad, t["positive_label"], f"Negative stem leaked in detail theme {t}")

    def test_handoff_persists_selected_quotes_and_custom_expert_and_status_lifecycle(self) -> None:
        _, ov = self._get("/api/v1/workbench/overview", {"all": "1"})
        p0 = next(f for f in ov["findings"] if f["is_safety"])
        qid = p0["quotes"][0]["voice_id"]

        st, res = self._post(
            "/api/v1/workbench/actions/handoff",
            {
                "product_id": p0["product_id"],
                "theme_id": p0["theme_id"],
                "title": f"{p0['product_title']}：{p0['title']}",
                "severity": "P0",
                "item_type": "risk",
                "selected_quote_ids": [qid],
                "expert_name": "品控与产品改良专家",
                "confirmed_cause_note": "已复核 US 站 USB-C 线束批次",
            },
        )
        self.assertEqual(st, 201)
        snap = res["baseline_snapshot"]
        self.assertEqual(snap["quote_ids"], [qid])
        self.assertIn("品控与产品改良专家", snap["confirmed_cause_note"])
        self.assertIn("已复核 US 站 USB-C 线束批次", snap["confirmed_cause_note"])

        # Advance lifecycle: pending_handoff -> app_in_progress -> launched_waiting -> improved
        aid = res["action_id"]
        st1, s1 = self._post(f"/api/v1/workbench/actions/{aid}/status", {"app_status": "in_progress"})
        self.assertEqual(st1, 200)
        self.assertEqual(s1["status"], "app_in_progress")

        st2, s2 = self._post(
            f"/api/v1/workbench/actions/{aid}/status",
            {"app_status": "launched", "launched_at": "2026-12-12T00:00:00Z"},
        )
        self.assertEqual(st2, 200)
        self.assertEqual(s2["status"], "launched_waiting")

        st3, s3 = self._post(
            f"/api/v1/workbench/actions/{aid}/retest",
            {"current_rate": 0.0, "baseline_rate": 0.025},
        )
        self.assertEqual(st3, 200)
        self.assertEqual(s3["status"], "improved")

    def test_report_generation_supports_role_lens_snippets_and_standard_ci_term(self) -> None:
        st, rep = self._post(
            "/api/v1/workbench/reports/generate",
            {
                "template_code": 3,
                "tier": "标准",
                "role_lens": "老板",
                "country": "US",
                "include_unconnected_plan": True,
                "saved_snippets": [
                    {"title": "US 站发烫与渗漏原话核验", "summary": "命中 5 条负面原话"}
                ],
            },
        )
        self.assertEqual(st, 200)
        body = rep["body"]
        summary = body["sections"]["结论摘要"]["summary"]
        self.assertIn("【老板经营摘要版】", summary)
        self.assertIn("95% 置信区间", summary)
        self.assertNotIn("95% 稳定区间", summary)
        disclaimers = "\n".join(body["sections"]["口径与局限声明"]["disclaimers"])
        self.assertIn("US 站", disclaimers)
        self.assertIn("待接入场景规划", disclaimers)
        self.assertIn("查数引用素材：US 站发烫与渗漏原话核验", disclaimers)
        self.assertIn("数据新鲜度提示", disclaimers)

    def test_onboarding_supports_adding_additional_own_product(self) -> None:
        st, res = self._post(
            "/api/v1/workbench/onboarding/submit",
            {
                "own_product": {
                    "url": "https://www.amazon.com/dp/B0WS000002",
                    "title": "暖芽便携温奶器 Mini",
                    "category": "母婴喂养",
                },
                "competitors": [],
                "primary_goal": "safety_rating",
                "default_role": "老板",
                "add_as_additional_own": True,
            },
        )
        self.assertEqual(st, 201)
        _, ov = self._get("/api/v1/workbench/overview")
        self.assertEqual(ov["own_products_count"], 2)

    def test_sub_issues_strictly_filtered_by_theme_and_sentiment(self) -> None:
        st, ov = self._get("/api/v1/workbench/overview?all=true")
        self.assertEqual(st, 200)
        positive_stems = ("便携小巧", "夜奶省心", "续航持久", "恒温稳定", "密封防漏", "材质安心")
        negative_stems = ("发烫", "漏水", "渗漏", "故障", "不适配", "破损", "偏差", "异味", "瑕疵")
        p0_found = False
        for item in ov["findings"]:
            labels = [si["label"] for si in item.get("sub_issues") or []]
            if item["layer"] == "urgent":
                for lbl in labels:
                    for stem in positive_stems:
                        self.assertNotIn(stem, lbl, f"Urgent finding {item['finding_id']} leaked positive sub-issue: {lbl}")
                if item["theme_id"] == "THM-PQ-01":
                    p0_found = True
                    # Strict PRD sub-cluster threshold: only themes with >= 5 voices emit sub-clusters (demo P0 has <5)
                    if int(item.get("numerator") or 0) >= 5:
                        self.assertEqual(labels, ["电气发烫 / 过热冒烟"])
                    else:
                        self.assertEqual(labels, [])
            elif item["layer"] == "opportunity":
                for lbl in labels:
                    for stem in negative_stems:
                        self.assertNotIn(stem, lbl, f"Opportunity finding {item['finding_id']} leaked negative sub-issue: {lbl}")
        self.assertTrue(p0_found)

    def test_themes_endpoint_scopes_voice_counts_by_product(self) -> None:
        st_all, body_all = self._get("/api/v1/workbench/themes")
        self.assertEqual(st_all, 200)
        total_all = sum(t["voice_count"] for t in body_all["themes"])
        self.assertEqual(total_all, 168)

        st_own, body_own = self._get("/api/v1/workbench/themes", {"product_scope": "own"})
        self.assertEqual(st_own, 200)
        total_own = sum(t["voice_count"] for t in body_own["themes"])
        self.assertEqual(total_own, 48)
        self.assertEqual(body_own["product_scope"], "own")

        st_comp, body_comp = self._get("/api/v1/workbench/themes", {"product_id": "prod_comp_06"})
        self.assertEqual(st_comp, 200)
        total_comp = sum(t["voice_count"] for t in body_comp["themes"])
        self.assertEqual(total_comp, 12)

    def test_template5_partial_readiness_and_shopify_note_alignment(self) -> None:
        st_t, body_t = self._get("/api/v1/workbench/reports/templates")
        self.assertEqual(st_t, 200)
        tpl5 = next(t for t in body_t["templates"] if t["template_code"] == 5)
        self.assertEqual(tpl5["readiness_status"], "partial")
        self.assertIn("站内问答（Q&A）", tpl5["missing_sources"])

        st_c, body_c = self._get("/api/v1/workbench/connections")
        self.assertEqual(st_c, 200)
        shopify = next(c for c in body_c["platforms"] if c["platform"] == "shopify")
        self.assertIn("只读订单与退货原因", shopify["note_cn"])
        self.assertNotIn("只读订单、退货与履约", shopify["note_cn"])


if __name__ == "__main__":
    unittest.main()
