"""Regression tests for M1+M2 Final Zero-Out Closure (P0 #1-#4, P1 #5-#10, P2 #1-#4)."""

from __future__ import annotations

import unittest

from backend.analytics.applications import compute_calibrated_nps
from backend.analytics.extended_insights import build_extended_scenarios
from backend.analytics.workspace_views import _extract_sub_issues, build_effect_attribution_series
from backend.core.db import Database
from backend.core.voc_config import (
    classify_theme_polarity,
    compute_comparison_delta,
    summarize_private_channel_voices,
)
from backend.reports.engine import run_report_publish_self_checks_v12


class FinalZeroOutRegressionTest(unittest.TestCase):
    def test_single_strict_polarity_state_machine_thresholds(self) -> None:
        """P0-1: Only pos_share>=30% AND neg_share>=30% marks 两极分化; 21.3% & 28.6% MUST NOT be polarized."""
        # Value-for-money: 258 pos / 70 neg / 15 neu -> 70/328 = 21.3% <= 25% -> pure_advantage
        vp = classify_theme_polarity(258, 70, 15, workspace_labeled_total=1134)
        self.assertEqual(vp["state"], "pure_advantage")
        self.assertFalse(vp["is_polarized"])
        self.assertTrue(vp["is_pure_advantage"])

        # Portability: 45 pos / 18 neg / 16 neu -> neg/(p+n)=28.6%, neg/tot=22.8% (< 30%) -> NOT polarized!
        port = classify_theme_polarity(45, 18, 16, workspace_labeled_total=1134)
        self.assertNotEqual(port["state"], "polarized")
        self.assertFalse(port["is_polarized"])
        self.assertEqual(port["state"], "watch_positive")

        # Size/Fit: 42 pos / 37 neg / 8 neu -> pos/tot=48.3%>=30%, neg/tot=42.5%>=30% -> polarized!
        fit = classify_theme_polarity(42, 37, 8, workspace_labeled_total=1134)
        self.assertEqual(fit["state"], "polarized")
        self.assertTrue(fit["is_polarized"])
        self.assertEqual(fit["label_cn"], "两极分化")

    def test_unified_private_channel_ticket_counter(self) -> None:
        """P0-2: Multi-label ticket with neutral first label + negative second label counts as negative everywhere."""
        voices = [
            {"voice_id": "z1", "product_id": "p1", "source_domain": "service_ticket", "occurred_at": "2026-03-01T00:00:00Z"},
            {"voice_id": "z2", "product_id": "p1", "source_domain": "service_ticket", "occurred_at": "2026-03-02T00:00:00Z"},
            {"voice_id": "z3", "product_id": "p1", "source_domain": "service_ticket", "occurred_at": "2026-03-03T00:00:00Z"},
            {"voice_id": "z4", "product_id": "p1", "source_domain": "service_ticket", "occurred_at": "2026-03-04T00:00:00Z"},
        ]
        labels = [
            # z1 has neutral first, negative second -> MUST count as negative (not neutral!)
            {"voice_id": "z1", "theme_id": "THM-CS-01", "sentiment": "neutral", "is_countable": 1, "label_method": "llm"},
            {"voice_id": "z1", "theme_id": "THM-PQ-05", "sentiment": "negative", "is_countable": 1, "label_method": "llm"},
            {"voice_id": "z2", "theme_id": "THM-VP-01", "sentiment": "positive", "is_countable": 1, "label_method": "llm"},
            {"voice_id": "z3", "theme_id": "THM-CS-07", "sentiment": "neutral", "is_countable": 1, "label_method": "llm"},
            # z4 unlabeled
        ]
        summary = summarize_private_channel_voices(voices, labels, own_product_ids=["p1"])
        self.assertEqual(summary["total_records"], 4)
        self.assertEqual(summary["labeled_count"], 3)
        self.assertEqual(summary["negative_count"], 1)
        self.assertEqual(summary["positive_count"], 1)
        self.assertEqual(summary["neutral_count"], 1)
        self.assertEqual(summary["unlabeled_count"], 1)
        self.assertEqual(summary["neutral_or_unlabeled_count"], 2)
        self.assertEqual(summary["negative_rate_pct"], 33.3)

        # Effect attribution series MUST match identically
        products = [{"product_id": "p1", "is_own_product": 1, "title": "Own"}]
        attr = build_effect_attribution_series(
            products,
            voices + [{"voice_id": "r1", "product_id": "p1", "source_domain": "review", "rating": 5, "occurred_at": "2026-03-05T00:00:00Z"}],
            labels + [{"voice_id": "r1", "theme_id": "THM-VP-01", "sentiment": "positive", "is_countable": 1, "label_method": "llm"}],
            [],
        )
        self.assertEqual(attr["private_channel_summary"]["negative_count"], summary["negative_count"])
        self.assertEqual(attr["private_channel_summary"]["labeled_count"], summary["labeled_count"])

    def test_nps_dynamic_disclaimer_and_net_counts(self) -> None:
        """P0-4 & P1-6: NPS returns promoter/detractor counts and NEVER claims survey anchor when unconnected."""
        res = compute_calibrated_nps(
            star_counts={5: 600, 4: 134, 3: 50, 2: 40, 1: 66},
            sentiment_counts={"positive": 650, "neutral": 90, "negative": 150},
            survey_anchor=None,
        )
        self.assertEqual(res["promoters_count"], 600)
        self.assertEqual(res["detractors_count"], 156)
        self.assertEqual(res["net_promoters"], 444)
        self.assertNotIn("与调研锚点加权校准", res["estimate_disclaimer"])
        self.assertIn("未接入售后调研问卷锚点", res["estimate_disclaimer"])

    def test_report_r6_blocks_when_not_all_active_p0_have_actions(self) -> None:
        """P1-6: If 3 active P0 themes exist in Section 3, Section 5 with only 2 P0 actions MUST be blocked."""
        body = {
            "sections": {
                "结论摘要": {"summary": "本期发现 3 类 P0 安全隐患，首要为「异味与有害化学残留」（13 条）。"},
                "关键发现与数据口径": {
                    "findings": [
                        {
                            "title_cn": "活跃 P0 安全隐患去重占比",
                            "five_tuple": {"numerator": 21, "denominator": 1134, "caliber": "unique_labeled_voices"},
                        }
                    ],
                    "own_unique_labeled_samples": 1134,
                },
                "重点主题与原话": {
                    "themes_by_volume": [
                        {"theme_id": "THM-PQ-03", "name_cn": "异味与有害化学残留", "is_safety": True, "negative_count": 13, "denominator": 1134},
                        {"theme_id": "THM-PQ-01", "name_cn": "电气与过热安全隐患", "is_safety": True, "negative_count": 7, "denominator": 1134},
                        {"theme_id": "THM-PQ-02", "name_cn": "物理伤害与尖锐风险", "is_safety": True, "negative_count": 3, "denominator": 1134},
                    ],
                    "themes_by_severity_rate": [
                        {"theme_id": "THM-PQ-03", "name_cn": "异味与有害化学残留", "is_safety": True, "negative_count": 13, "denominator": 1134},
                    ],
                    "quotes": [],
                },
                "竞品与市场对照": {"基准统计方式": "竞品中位数", "对标口径": "公开评论同口径"},
                "建议动作包": {
                    "actions": [
                        {"priority": "P0", "title": "P0 1"},
                        {"priority": "P0", "title": "P0 2"},
                    ]
                },
                "口径与局限声明": {"disclaimers": []},
            }
        }
        chk = run_report_publish_self_checks_v12(body, context={"strict_v12_checks": True, "has_p0_safety": True})
        self.assertEqual(chk["status"], "HARD_BLOCK")
        self.assertIn("R6_NON_EMPTY_ACTION_PACK", chk["failed_codes"])

    def test_subcluster_strict_min_5_and_distinct_vp_labels(self) -> None:
        """P1-7 & P2-4: Sub-clusters strictly require >=5 voices & >=2 hits; VP-01 vs VP-04 have distinct names."""
        three_p0 = [
            {"content_redacted": "Sharp plastic edge cut my finger", "translated_zh": "边缘尖锐割伤"},
            {"content_redacted": "Sharp debris inside", "translated_zh": "内部碎屑尖锐"},
            {"content_redacted": "Plastic shattered", "translated_zh": "塑料碎裂"},
        ]
        self.assertEqual(_extract_sub_issues(three_p0, sentiment="negative", theme_id="THM-PQ-02"), [])

        vp01_voices = [{"content_redacted": "Overpriced and too expensive for what it is", "translated_zh": "太贵性价比低"}] * 6
        vp04_voices = [{"content_redacted": "Detergent tablets and refill pods cost too much", "translated_zh": "洗涤片耗材贵"}] * 6
        s1 = [x["label"] for x in _extract_sub_issues(vp01_voices, sentiment="negative", theme_id="THM-VP-01")]
        s4 = [x["label"] for x in _extract_sub_issues(vp04_voices, sentiment="negative", theme_id="THM-VP-04")]
        self.assertTrue(s1 and s4)
        self.assertEqual(set(s1) & set(s4), set())

    def test_qa_does_not_double_count_zendesk_and_no_report_num_5(self) -> None:
        """P1-9: Zendesk pre-purchase subset never flips qa.connected=True and detail never exposes '报告 #5'."""
        voices = [
            {
                "voice_id": "t1",
                "source_domain": "service_ticket",
                "journey_node": "pre_purchase_qa",
                "content_redacted": "Does this fit glass bottles?",
            }
        ]
        ext = build_extended_scenarios(voices, [], [], [], {"active_mode": "real_only", "calibrated_domains": frozenset(), "calibrated_codes": frozenset()})
        self.assertFalse(ext["qa"]["connected"])
        self.assertEqual(ext["qa"]["pre_purchase_ticket_count"], 1)
        self.assertNotIn("报告 #5", ext["qa"]["detail"])
        self.assertNotIn("报告 #8", ext["ai_visibility"]["detail"])

    def test_display_aligned_comparison_delta_no_rounding_drift(self) -> None:
        """P2-1: 10.72% vs 12.06% displays 10.7% vs 12.1% -> delta MUST be -1.4pp (not -1.3pp)."""
        d1 = compute_comparison_delta(10.72, 12.06, higher_is_better=True)
        self.assertEqual(d1["delta_pp"], -1.4)
        d2 = compute_comparison_delta(8.04, 2.86, higher_is_better=False)
        self.assertEqual(d2["delta_pp"], 5.1)


if __name__ == "__main__":
    unittest.main()
