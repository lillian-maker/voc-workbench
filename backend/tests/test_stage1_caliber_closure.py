"""Stage 1 caliber & state closure regression tests (items 1-2 through 1-14)."""

from __future__ import annotations

import json
import re
import unittest

from backend.analytics.workspace_views import _GENERIC_NEGATIVE_FACETS, _GENERIC_POSITIVE_FACETS, _extract_sub_issues
from backend.api.server import VocApiRouter
from backend.core.db import Database
from backend.core.text_clean import validate_translation_zh
from backend.core.voc_config import (
    P0_HARDWARE_SAFETY_THEME_IDS,
    classify_selling_point_advantage,
    compute_comparison_delta,
    load_core_themes,
)
from backend.reports.engine import run_report_publish_self_checks_v12
from backend.run_server import seed_demo_database

_INTERNAL_CODE_RE = re.compile(
    r"\b(?:DIH|D0[1-9]|D1[0-9]|D2[0-9]|D3[0-4]|MONITORED_PRODUCTS|LISTING_PACK|FULFILLMENT)\b"
)


class Stage1CaliberClosureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        self.db.apply_migrations()
        seed_demo_database(self.db)
        self.router = VocApiRouter(
            self.db,
            {
                "tok_admin": {
                    "tenant_id": "tenant_ws",
                    "workspace_id": "ws_main",
                    "user_id": "u_admin",
                    "role": "admin",
                }
            },
        )
        self.headers = {"Authorization": "Bearer tok_admin"}

    def tearDown(self) -> None:
        self.db.close()

    def test_1_3_differentiation_requires_beating_competitor_median(self) -> None:
        lead = classify_selling_point_advantage("pure_advantage", 1.2)
        self.assertTrue(lead["is_differentiated"])
        self.assertIn("差异化", lead["label_cn"])

        lag = classify_selling_point_advantage("pure_advantage", -1.3)
        self.assertFalse(lag["is_differentiated"])
        self.assertNotIn("差异化", lag["label_cn"])
        self.assertIn("纯净正向", lag["label_cn"])

        flat = classify_selling_point_advantage("pure_advantage", 0.0)
        self.assertFalse(flat["is_differentiated"])
        self.assertNotIn("差异化", flat["label_cn"])

        cmp_neg = compute_comparison_delta(10.3, 12.1, higher_is_better=False)
        self.assertEqual(cmp_neg["delta_pp"], -1.8)
        self.assertEqual(cmp_neg["text_cn"], "低于竞品 1.8pp（较好）")

        cmp_pos = compute_comparison_delta(10.7, 12.1, higher_is_better=True)
        self.assertEqual(cmp_pos["delta_pp"], -1.4)
        self.assertEqual(cmp_pos["text_cn"], "低于竞品 1.4pp（较差）")

    def test_1_8_subclusters_never_leak_across_themes_or_p0(self) -> None:
        p0_labels = {lbl for lbl, _, tids in _GENERIC_NEGATIVE_FACETS if tids & P0_HARDWARE_SAFETY_THEME_IDS}
        for lbl, _, tids in _GENERIC_NEGATIVE_FACETS:
            if lbl in p0_labels:
                self.assertTrue(
                    tids.issubset(P0_HARDWARE_SAFETY_THEME_IDS),
                    f"P0 facet {lbl} leaked to non-P0 themes: {tids - P0_HARDWARE_SAFETY_THEME_IDS}",
                )
        # THM-PQ-05 must NEVER emit 漏水渗漏 / 密封失效; THM-UD-07 must NEVER emit 异味刺鼻 / 化学残留
        voices_mixed = [
            {"content_redacted": "It leaked water everywhere and smells like chemical plastic.", "translated_zh": "到处漏水，还有刺鼻塑料化学异味。"}
        ] * 6
        pq05_subs = [s["label"] for s in _extract_sub_issues(voices_mixed, sentiment="negative", theme_id="THM-PQ-05")]
        ud07_subs = [s["label"] for s in _extract_sub_issues(voices_mixed, sentiment="negative", theme_id="THM-UD-07")]
        self.assertNotIn("漏水渗漏 / 密封失效", pq05_subs)
        self.assertNotIn("异味刺鼻 / 化学残留", ud07_subs)
        # Unmapped theme must return [] instead of falling back to global rules (including P0 rules)
        unmapped = _extract_sub_issues(voices_mixed, sentiment="negative", theme_id="THM-VP-08")
        self.assertEqual(unmapped, [])
        # Also confirm no facet label duplicates a different core theme's exact name
        core_names = {tid: str(t["name_cn"]) for tid, t in load_core_themes().items()}
        for pool in (_GENERIC_NEGATIVE_FACETS, _GENERIC_POSITIVE_FACETS):
            for lbl, _, tids in pool:
                for other_tid, other_name in core_names.items():
                    if other_tid not in tids:
                        self.assertNotEqual(lbl, other_name)

    def test_1_11_all_public_get_endpoints_have_zero_internal_codes(self) -> None:
        endpoints = [
            "/api/v1/health",
            "/api/v1/auth/me",
            "/api/v1/workbench/overview",
            "/api/v1/workbench/products",
            "/api/v1/workbench/products/prod_ws_01",
            "/api/v1/workbench/actions",
            "/api/v1/workbench/reports",
            "/api/v1/workbench/reports/templates",
            "/api/v1/workbench/connections",
            "/api/v1/workbench/uploads",
            "/api/v1/workbench/datasets",
            "/api/v1/workbench/query/quota",
            "/api/v1/workbench/billing",
            "/api/v1/workbench/collections/jobs",
            "/api/v1/workbench/onboarding",
            "/api/v1/workbench/expert-auth",
            "/api/v1/workbench/filters",
        ]
        self.assertEqual(len(endpoints), 17)
        for ep in endpoints:
            st, body = self.router.handle_request("GET", ep, headers=self.headers)
            self.assertEqual(st, 200, (ep, st, body))
            raw = json.dumps(body, ensure_ascii=False)
            hits = sorted(set(_INTERNAL_CODE_RE.findall(raw)))
            self.assertEqual(hits, [], f"Internal code leak in {ep}: {hits}")

    def test_1_12_pseudo_truncated_blocks_double_dot_ellipsis(self) -> None:
        ok_bad, reasons_bad = validate_translation_zh(
            "Just bought it a month ago and its not working already..",
            "我才买了一个月，现在就已经不能用了……",
        )
        self.assertFalse(ok_bad)
        self.assertIn("pseudo_truncated", reasons_bad)

        ok_good, reasons_good = validate_translation_zh(
            "Just bought it a month ago and its not working already..",
            "我才买了一个月，现在就已经不能用了。",
        )
        self.assertTrue(ok_good, reasons_good)

    def test_1_14_r5_blocks_generic_summary_without_concrete_topic_names(self) -> None:
        hollow_body = {
            "sections": {
                "结论摘要": {"summary": "共识别 10 个新品改良与差异化机会，其中 10 个具备跨站点扩张潜质。"},
                "关键发现与数据口径": {
                    "own_total_samples": 48,
                    "own_unique_labeled_samples": 48,
                    "channel_breakdown": [{"domain": "review", "count": 48}],
                    "findings": [
                        {
                            "name": "核心功能失效与故障改良机会",
                            "title_cn": "#1 核心功能失效与故障改良机会（S 级）",
                            "metric_label": "核心功能失效与故障 · 主题内不满占比",
                            "five_tuple": {
                                "metric_name": "opp_1",
                                "value": 0.5,
                                "numerator": 10,
                                "denominator": 20,
                                "ci_low": 0.3,
                                "ci_high": 0.7,
                                "time_window": "全部时间",
                                "caliber": "workspace_market_opportunity_gap",
                            },
                        }
                    ],
                },
                "重点主题与原话": {
                    "themes_by_volume": [{"theme_id": "THM-PQ-05", "name_cn": "核心功能失效与故障", "volume": 10, "negative_count": 7, "denominator": 48, "severity_rate": 0.1458}],
                    "themes_by_severity_rate": [{"theme_id": "THM-PQ-05", "name_cn": "核心功能失效与故障", "volume": 10, "negative_count": 7, "denominator": 48, "severity_rate": 0.1458}],
                    "quotes": [],
                },
                "竞品与市场对照": {"对标口径": "公开评论同口径 · 竞品中位数", "基准统计方式": "竞品中位数", "本品样本数": 38},
                "建议动作包": {"actions": [{"title": "排查功能故障", "priority": "P1"}]},
                "口径与局限声明": {"disclaimers": []},
            }
        }
        ctx = {
            "strict_v12_checks": True,
            "expected_own_denominator": 48,
            "total_workspace_samples": 168,
            "expected_own_public_samples": 38,
            "has_p0_or_high_risk": True,
        }
        res = run_report_publish_self_checks_v12(hollow_body, ctx)
        self.assertFalse(res["passed"])
        self.assertIn("R5_NON_EMPTY_QUANT_SUMMARY", res["failed_codes"])

        # Report #1 generated via router must auto-populate concrete Top 3 names and PASS R5
        st_r1, r1 = self.router.handle_request(
            "POST", "/api/v1/workbench/reports/generate", headers=self.headers, body={"template_code": 1}
        )
        self.assertEqual(st_r1, 200, r1)
        r1_sum = r1["body"]["sections"]["结论摘要"]["summary"]
        self.assertIn("「", r1_sum)
        self.assertIn("排名前三", r1_sum)

    def test_1_13_report4_defaults_to_30_days_window(self) -> None:
        st_r4, r4 = self.router.handle_request(
            "POST", "/api/v1/workbench/reports/generate", headers=self.headers, body={"template_code": 4}
        )
        self.assertEqual(st_r4, 200, r4)
        disclaimers = "\n".join(r4["body"]["sections"]["口径与局限声明"]["disclaimers"])
        self.assertIn("近 30 天", disclaimers)


if __name__ == "__main__":
    unittest.main()
