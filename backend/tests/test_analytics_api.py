"""Comprehensive unittest suite for VOC Analytics, 8 Reports, Effect Review (N9), and voc.* API."""

from __future__ import annotations

import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Ensure /Users/ll/Documents/Sage/VOC工作台/voc-workbench is on sys.path for `backend.*` imports
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.analytics.applications import (
    LOGISTICS_71_CODES,
    N10_ATTRIBUTION_LABEL,
    compute_ai_search_visibility_n10,
    compute_calibrated_nps,
    compute_extended_scenarios,
    compute_logistics_and_batch_rr,
    compute_marketing_matrix,
    compute_new_product_opportunity,
    compute_product_health,
    evaluate_risk_alerts,
)
from backend.analytics.effect_review import (
    evaluate_effect_backtest,
    run_n9_retest,
    sync_app_task_status,
)
from backend.analytics.sound_base import (
    bayesian_shrinkage,
    build_five_tuple,
    dual_sort_themes,
    generate_daily_and_weekly_digest,
    run_self_checks_x1_to_x6,
    subcluster_same_label,
    wilson_ci,
)
from backend.api.server import VOC_CAPABILITIES, VocApiRouter
from backend.core.db import Database
from backend.core.pii import assert_zero_pii
from backend.reports.engine import (
    BudgetCircuitBreakerError,
    REPORT_TEMPLATES,
    SIX_SECTION_KEYS,
    generate_and_publish_report,
    get_price_catalog,
)


def _seed_virtual_tenant(db: Database) -> None:
    """Seed virtualized multi-product VOC dataset for V21/V29/A16/A20 tests."""
    now = datetime.now(timezone.utc).isoformat()
    with db.transaction():
        db.execute(
            "INSERT INTO tenants (tenant_id, workspace_id, name, subscription_tier) VALUES (?, ?, ?, ?)",
            ("t_demo", "ws_demo", "Demo Brand Tenant", "growth"),
        )
        db.execute(
            """
            INSERT INTO monitored_products (
                product_id, tenant_id, workspace_id, slot_index, is_own_product,
                platform, site, country_code, external_sku_or_asin, title, category
            ) VALUES (?, ?, ?, 0, 1, 'amazon', 'US', 'US', 'B0OWN0001', 'AeroBlend Pro Blender', 'Kitchen')
            """,
            ("prod_own_1", "t_demo", "ws_demo"),
        )
        db.execute(
            """
            INSERT INTO monitored_products (
                product_id, tenant_id, workspace_id, parent_own_product_id, slot_index, is_own_product,
                platform, site, country_code, external_sku_or_asin, title, category
            ) VALUES (?, ?, ?, 'prod_own_1', 1, 0, 'amazon', 'US', 'US', 'B0CMP0001', 'RivalMix Blender', 'Kitchen')
            """,
            ("prod_cmp_1", "t_demo", "ws_demo"),
        )
        db.execute(
            """
            INSERT INTO theme_trees (
                theme_id, tenant_id, workspace_id, layer, name_cn, name_en, definition, dept_owner, risk_level, gate_status
            ) VALUES (?, ?, ?, 'core', '电池与发热', 'Battery & Overheating', 'Thermal and battery issues', 'rd', 'P1', 'passed')
            """,
            ("thm_thermal", "t_demo", "ws_demo"),
        )
        db.execute(
            """
            INSERT INTO theme_trees (
                theme_id, tenant_id, workspace_id, layer, name_cn, name_en, definition, dept_owner, risk_level, gate_status
            ) VALUES (?, ?, ?, 'core', '包装破损', 'Packaging Damage', 'Transit box damage', 'logistics', 'P2', 'passed')
            """,
            ("thm_pack", "t_demo", "ws_demo"),
        )

        # Insert redacted voices + countable model labels
        sample_voices = [
            ("v_1", "prod_own_1", 1, 5.0, "Great motor power and easy to clean.", "thm_thermal", "positive"),
            ("v_2", "prod_own_1", 1, 5.0, "Smoothies come out silky every morning.", "thm_pack", "positive"),
            ("v_3", "prod_own_1", 1, 1.0, "Unit started to smoke and burn smell after 2 minutes!", "thm_thermal", "negative"),
            ("v_4", "prod_own_1", 1, 2.0, "Outer box arrived crushed with no padding.", "thm_pack", "negative"),
            ("v_5", "prod_cmp_1", 0, 3.0, "Decent blender but noisy motor.", "thm_thermal", "neutral"),
            ("v_6", "prod_cmp_1", 0, 1.0, "Lid cracked and leaked liquid during shipping.", "thm_pack", "negative"),
        ]
        for idx, (vid, pid, is_own, rating, text, tid, sent) in enumerate(sample_voices, start=1):
            db.execute(
                """
                INSERT INTO voices (
                    voice_id, tenant_id, workspace_id, product_id, source_domain,
                    platform, site, country_code, occurred_at, rating, is_own_product,
                    content_redacted, pii_redacted_at, pii_findings_count, dedup_hash
                ) VALUES (?, ?, ?, ?, 'review', 'amazon', 'US', 'US', ?, ?, ?, ?, ?, 0, ?)
                """,
                (vid, "t_demo", "ws_demo", pid, now, rating, is_own, text, now, f"dh_{idx}"),
            )
            db.execute(
                """
                INSERT INTO label_results (
                    label_id, tenant_id, workspace_id, voice_id, theme_id,
                    sentiment, intensity, confidence, label_method, is_countable, api_route
                ) VALUES (?, ?, ?, ?, ?, ?, 4, 0.92, 'model', 1, 'API1')
                """,
                (f"lbl_{idx}", "t_demo", "ws_demo", vid, tid, sent),
            )

        # Expert grants: Level 4 (aggregated only), Level 3 (scoped quotes), and Revoked
        db.execute(
            """
            INSERT INTO expert_grants (
                grant_id, tenant_id, workspace_id, expert_id, level,
                decision_scope, scope_ref_id, granted_by
            ) VALUES ('grt_l4', 't_demo', 'ws_demo', 'exp_l4', 4, 'workspace', 'ws_demo', 'usr_admin')
            """
        )
        db.execute(
            """
            INSERT INTO expert_grants (
                grant_id, tenant_id, workspace_id, expert_id, level,
                decision_scope, scope_ref_id, granted_by
            ) VALUES ('grt_l3', 't_demo', 'ws_demo', 'exp_l3', 3, 'product', 'prod_own_1', 'usr_admin')
            """
        )
        db.execute(
            """
            INSERT INTO expert_grants (
                grant_id, tenant_id, workspace_id, expert_id, level,
                decision_scope, scope_ref_id, granted_by, revoked_at
            ) VALUES ('grt_rev', 't_demo', 'ws_demo', 'exp_rev', 4, 'workspace', 'ws_demo', 'usr_admin', ?)
            """,
            (now,),
        )


def _make_n10_runs(visible_pattern_count: int) -> list:
    """Build 30 frozen questions x 4 platforms x 3 runs (360 runs total)."""
    platforms = ("ChatGPT", "Perplexity", "Gemini", "Google AI Overview")
    runs = []
    cell_idx = 0
    for q in range(1, 31):
        for plat in platforms:
            is_vis = cell_idx < visible_pattern_count
            for run_num in (1, 2, 3):
                # Majority >= 2/3 for visible cells (2 hits, 1 miss); 0 hits for non-visible
                hit = (run_num <= 2) if is_vis else False
                runs.append(
                    {
                        "question_id": f"Q{q:02d}",
                        "platform": plat,
                        "run_number": run_num,
                        "brand_mentioned": hit,
                    }
                )
            cell_idx += 1
    return runs


class TestSoundBase(unittest.TestCase):
    def test_wilson_bayesian_and_five_tuple(self) -> None:
        rate, lo, hi = wilson_ci(25, 100)
        self.assertAlmostEqual(rate, 0.25, places=4)
        self.assertTrue(0.16 < lo < rate < hi < 0.36)

        shrunk = bayesian_shrinkage(2, 5, prior_rate=0.10, prior_weight=10.0)
        self.assertAlmostEqual(shrunk, (2 + 1.0) / 15.0, places=6)

        ft = build_five_tuple("neg_rate", 25, 100, "model_only", "v1.0", object_id="p1", time_window="30d")
        for key in ("value", "numerator", "denominator", "ci_low", "ci_high", "caliber", "param_version"):
            self.assertIn(key, ft)
        self.assertTrue(ft["ci_low"] <= ft["value"] <= ft["ci_high"])

    def test_dual_sort_and_n5_subclustering(self) -> None:
        ranked = dual_sort_themes(
            [
                {"theme_id": "t_high_vol", "volume": 100, "negative_count": 10, "denominator": 100},
                {"theme_id": "t_high_sev", "volume": 20, "negative_count": 15, "denominator": 20},
            ]
        )
        self.assertEqual(ranked["by_volume"][0]["theme_id"], "t_high_vol")
        self.assertEqual(ranked["by_severity_rate"][0]["theme_id"], "t_high_sev")

        centroids = [
            {
                "subcluster_id": "sub_cable",
                "subcluster_version": "2026Q2-v1",
                "frozen_quarter": "2026Q2",
                "label_cn": "电源线过热",
                "label_en": "Power cord overheating",
                "keywords": ["cord", "cable", "plug", "hot"],
            },
            {
                "subcluster_id": "sub_motor",
                "subcluster_version": "2026Q2-v1",
                "frozen_quarter": "2026Q2",
                "label_cn": "电机异响",
                "label_en": "Motor noise",
                "keywords": ["motor", "loud", "grinding", "noise"],
            },
        ]
        quotes = [
            {"quote_id": "q1", "content_redacted": "The power cord and plug got extremely hot."},
            {"quote_id": "q2", "content_redacted": "Motor makes loud grinding noise."},
        ]
        res1 = subcluster_same_label(quotes, centroids)
        res2 = subcluster_same_label(quotes, centroids)
        self.assertEqual(res1, res2)  # Deterministic
        self.assertEqual(res1["subcluster_version"], "2026Q2-v1")
        self.assertEqual(res1["assignments"][0]["subcluster_id"], "sub_cable")
        self.assertEqual(res1["assignments"][1]["subcluster_id"], "sub_motor")

    def test_x1_to_x6_fault_injection(self) -> None:
        clean = run_self_checks_x1_to_x6(
            {
                "sample_size": 120,
                "source_mix": {"review": 70, "qa": 30, "ticket": 20},
                "duplicate_rate": 0.05,
                "max_time_gap_days": 2.0,
                "rule_counted_labels": 0,
                "denominator_mismatch": False,
            }
        )
        self.assertEqual(clean["status"], "PASS")

        soft = run_self_checks_x1_to_x6(
            {
                "sample_size": 20,
                "source_mix": {"review": 19, "qa": 1},
                "duplicate_rate": 0.05,
                "max_time_gap_days": 10.0,
                "rule_counted_labels": 0,
            }
        )
        self.assertEqual(soft["status"], "SOFT_DEGRADE")

        # X5 rule-only label contamination MUST HARD_BLOCK (P15 invariant)
        x5_block = run_self_checks_x1_to_x6(
            {
                "sample_size": 200,
                "duplicate_rate": 0.01,
                "max_time_gap_days": 1.0,
                "rule_counted_labels": 1,
            }
        )
        self.assertEqual(x5_block["status"], "HARD_BLOCK")
        x5_entry = [c for c in x5_block["checks"] if c["code"] == "X5"][0]
        self.assertEqual(x5_entry["status"], "HARD_BLOCK")

        # X3 duplicate burst > 35% and X6 denominator mismatch -> HARD_BLOCK
        x3_x6 = run_self_checks_x1_to_x6(
            {
                "sample_size": 100,
                "duplicate_rate": 0.42,
                "denominator_mismatch": True,
            }
        )
        self.assertEqual(x3_x6["status"], "HARD_BLOCK")

    def test_daily_and_weekly_digest(self) -> None:
        now = datetime.now(timezone.utc)
        voices = [
            {
                "voice_id": "v1",
                "product_id": "p1",
                "theme_id": "thm_1",
                "rating": 1.0,
                "sentiment": "negative",
                "occurred_at": (now - timedelta(hours=3)).isoformat(),
                "content_redacted": "Contact john@example.com about broken lid",
            },
            {
                "voice_id": "v2",
                "product_id": "p1",
                "theme_id": "thm_1",
                "rating": 5.0,
                "sentiment": "positive",
                "occurred_at": (now - timedelta(days=3)).isoformat(),
                "content_redacted": "Works nicely",
            },
        ]
        digest = generate_daily_and_weekly_digest(
            voices, [{"severity": "P0", "product_id": "p1"}], reference_time=now
        )
        self.assertEqual(digest["daily_negative_digest"]["negative_count"], 1)
        self.assertEqual(digest["weekly_brief"]["total_voices"], 2)
        assert_zero_pii(json.dumps(digest, ensure_ascii=False))


class TestCoreAppsAndExtendedScenarios(unittest.TestCase):
    def test_app1_opportunity_and_app2_health(self) -> None:
        opp = compute_new_product_opportunity(
            [
                {"opportunity_id": "o1", "name": "Quiet Blender", "demand_gap": 0.6, "dissatisfaction_rate": 0.4, "competitor_weakness": 0.7, "market_growth": 0.8},
                {"opportunity_id": "o2", "name": "Mini Cup", "demand_gap": 0.2, "dissatisfaction_rate": 0.15, "competitor_weakness": 0.2, "market_growth": 0.3},
            ]
        )
        self.assertEqual(opp["opportunities"][0]["opportunity_id"], "o1")
        self.assertTrue(opp["opportunities"][0]["n1_expansion_flag"])
        self.assertFalse(opp["opportunities"][1]["n1_expansion_flag"])

        health = compute_product_health(
            {
                "product_id": "prod_1",
                "total_reviews": 100,
                "positive_reviews": 50,
                "negative_reviews": 40,
                "one_star_reviews": 25,
                "avg_rating": 3.1,
                "return_rate": 0.12,
                "p0_alerts": 1,
                "themes": [
                    {"theme_id": "t1", "negative_count": 40, "positive_count": 10, "total_count": 50, "risk_level": "P0"},
                    {"theme_id": "t2", "negative_count": 5, "positive_count": 85, "total_count": 90, "risk_level": "P3"},
                ],
            }
        )
        self.assertEqual(health["recommendation_category"], "立刻修补")
        self.assertGreater(health["one_star_gap_impact"]["estimated_star_lift"], 0.0)
        recs = {t["theme_id"]: t["recommendation"] for t in health["theme_recommendations"]}
        self.assertEqual(recs["t1"], "立刻修补")
        self.assertEqual(recs["t2"], "保持优势")

    def test_app3_logistics_71_codes_and_batch_rr(self) -> None:
        self.assertEqual(len(LOGISTICS_71_CODES), 71)
        records = []
        # Batch A: 30 defects, 20 ok (60% defect rate)
        for i in range(30):
            records.append({"record_id": f"a_d_{i}", "batch_id": "BATCH_A", "text": "Outer box crushed in transit", "is_defect": True})
        for i in range(20):
            records.append({"record_id": f"a_ok_{i}", "batch_id": "BATCH_A", "text": "Delivered fine", "is_defect": False})
        # Batch B: 5 defects, 95 ok (5% defect rate)
        for i in range(5):
            records.append({"record_id": f"b_d_{i}", "batch_id": "BATCH_B", "text": "Customs hold delayed", "is_defect": True})
        for i in range(95):
            records.append({"record_id": f"b_ok_{i}", "batch_id": "BATCH_B", "text": "Delivered fine", "is_defect": False})

        res = compute_logistics_and_batch_rr(records)
        self.assertEqual(res["taxonomy_size"], 71)
        self.assertEqual(res["mutually_exclusive_sum"], len(records))
        batch_a = [b for b in res["batch_attribution"] if b["batch_id"] == "BATCH_A"][0]
        self.assertGreater(batch_a["relative_risk"], 5.0)
        self.assertTrue(batch_a["is_significant"])
        self.assertTrue(batch_a["is_elevated_risk"])

    def test_app4_marketing_and_app5_calibrated_nps(self) -> None:
        mkt = compute_marketing_matrix(
            listing_claims=[
                {"country_code": "US", "selling_point": "whisper_quiet", "listing_prominence": 0.9},
            ],
            review_signals=[
                {"country_code": "US", "selling_point": "whisper_quiet", "mentions": 40, "positive_mentions": 15, "negative_mentions": 25, "total_reviews": 100},
                {"country_code": "US", "selling_point": "dishwasher_safe", "mentions": 30, "positive_mentions": 27, "negative_mentions": 1, "total_reviews": 100},
            ],
        )
        self.assertEqual(len(mkt["over_promises"]), 1)
        self.assertEqual(mkt["over_promises"][0]["selling_point"], "whisper_quiet")
        self.assertEqual(len(mkt["listing_gaps"]), 1)
        self.assertEqual(mkt["listing_gaps"][0]["selling_point"], "dishwasher_safe")

        nps = compute_calibrated_nps(
            star_counts={5: 70, 4: 15, 3: 5, 2: 5, 1: 5},
            sentiment_counts={"positive": 75, "neutral": 10, "negative": 15},
            survey_anchor={"promoters": 68, "passives": 20, "detractors": 12},
            prev_nps=32.0,
            prev_n=100,
            theme_contributions=[{"theme_id": "thm_noise", "positive_count": 2, "negative_count": 12}],
        )
        self.assertTrue(nps["estimate_disclaimer"].strip())
        self.assertIn("估算值", nps["estimate_disclaimer"])
        self.assertNotIn("CR-", nps["estimate_disclaimer"])
        self.assertTrue(nps["period_comparison"]["is_significant"])
        self.assertEqual(nps["theme_waterfall"][0]["theme_id"], "thm_noise")

    def test_app6_risk_alerts_p0_p1_and_72h_dedup(self) -> None:
        base_ts = datetime(2026, 4, 10, 10, 0, tzinfo=timezone.utc)
        events = [
            {
                "voice_id": "v_p0_1",
                "product_id": "p1",
                "theme_id": "thm_thermal",
                "content_redacted": "The battery caught fire and caused a burn.",
                "occurred_at": base_ts.isoformat(),
            },
            {
                "voice_id": "v_p0_2",
                "product_id": "p1",
                "theme_id": "thm_thermal",
                "content_redacted": "Smoke came out of the charger!",
                "occurred_at": (base_ts + timedelta(hours=12)).isoformat(),
            },
            {
                "product_id": "p1",
                "theme_id": "thm_pack",
                "count": 8,
                "rate": 0.25,
                "baseline_rate": 0.05,
                "intensity": 4.5,
                "series": [0.04, 0.05, 0.05, 0.04, 0.05, 0.25],
                "occurred_at": base_ts.isoformat(),
            },
        ]
        res = evaluate_risk_alerts(events, dedup_window_hours=72.0)
        self.assertEqual(res["counts_by_severity"]["P0"], 1)  # 2 P0 events within 72h merged into 1
        self.assertEqual(res["dedup_merged_count"], 1)
        p0 = [a for a in res["alerts"] if a["severity"] == "P0"][0]
        self.assertEqual(p0["merged_count"], 2)
        self.assertEqual(res["counts_by_severity"]["P1"], 1)

    def test_extended_7a_to_7h_and_n10_mcnemar(self) -> None:
        # 7f Zendesk D18 + public Q&A D08 fusion
        res_7f = compute_extended_scenarios(
            "7f",
            {
                "zendesk_tickets": [{"topic": "voltage_220v", "count": 4}],
                "public_qa": [{"topic": "voltage_220v", "count": 3}],
            },
        )
        self.assertEqual(res_7f["qa_gaps"][0]["combined_volume"], 7)

        # 7h N10 AI Search Visibility: Significant lift (24/120 = 20% -> 48/120 = 40%, +20pp)
        period_a = _make_n10_runs(24)
        period_b_sig = _make_n10_runs(48)
        sig_res = compute_ai_search_visibility_n10(period_b_sig, period_a)
        self.assertEqual(sig_res["attribution_label"], N10_ATTRIBUTION_LABEL)
        self.assertEqual(sig_res["total_evaluated_cells"], 120)
        self.assertTrue(sig_res["mcnemar_test"]["is_significant"])
        self.assertLess(sig_res["mcnemar_test"]["p_value"], 0.05)
        self.assertGreaterEqual(sig_res["mcnemar_test"]["delta_pp"], 5.0)

        # 7h N10 Non-significant change (24/120 -> 26/120, +1.67pp)
        period_b_ns = _make_n10_runs(26)
        ns_res = compute_ai_search_visibility_n10(period_b_ns, period_a)
        self.assertFalse(ns_res["mcnemar_test"]["is_significant"])
        self.assertEqual(ns_res["attribution_label"], "8周观测窗 · 弱归因")


class TestEffectReviewN9(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        self.db.apply_migrations()
        _seed_virtual_tenant(self.db)

    def tearDown(self) -> None:
        self.db.close()

    def test_p0_retest_schedule_did_backtest_and_relapse_reopen(self) -> None:
        with self.db.transaction():
            self.db.execute(
                """
                INSERT INTO action_items (
                    action_id, tenant_id, workspace_id, item_type, severity,
                    product_id, theme_id, title, status
                ) VALUES ('act_p0', 't_demo', 'ws_demo', 'risk', 'P0', 'prod_own_1', 'thm_thermal', 'Fix thermal fuse', 'pending_handoff')
                """
            )
            self.db.execute(
                """
                INSERT INTO action_items (
                    action_id, tenant_id, workspace_id, item_type, severity,
                    product_id, theme_id, title, status
                ) VALUES ('act_p2', 't_demo', 'ws_demo', 'improve', 'P2', 'prod_own_1', 'thm_pack', 'Reinforce carton', 'pending_handoff')
                """
            )

        synced_p0 = sync_app_task_status(
            self.db, "act_p0", "launched", launched_at="2026-04-01T00:00:00Z",
            tenant_id="t_demo", workspace_id="ws_demo",
        )
        self.assertEqual(synced_p0["status"], "launched_waiting")
        self.assertEqual(synced_p0["retest_schedule_parsed"]["label"], "+7/+21/+30d")
        self.assertEqual(synced_p0["retest_schedule_parsed"]["offsets_days"], [7, 21, 30])

        synced_p2 = sync_app_task_status(
            self.db, "act_p2", "launched", launched_at="2026-04-01T00:00:00Z",
            tenant_id="t_demo", workspace_id="ws_demo",
        )
        self.assertEqual(synced_p2["retest_schedule_parsed"]["label"], "+7/+21/+30d")
        self.assertEqual(synced_p2["retest_schedule_parsed"]["offsets_days"], [7, 21, 30])

        # DiD backtest (treatment drops 0.25 -> 0.08, control stays 0.22 -> 0.21)
        did = evaluate_effect_backtest(
            pre_treat=(50, 200),
            post_treat=(16, 200),
            pre_ctrl=(44, 200),
            post_ctrl=(42, 200),
        )
        self.assertEqual(did["eval_method"], "DiD")
        self.assertEqual(did["verdict"], "improved")
        self.assertLess(did["effect_delta"], -0.10)

        # N9 relapse auto-reopen
        retested = run_n9_retest(synced_p0, current_rate=0.22, baseline_rate=0.25, db=self.db)
        self.assertTrue(retested["is_relapsed"])
        self.assertEqual(retested["reopen_count"], 1)
        self.assertEqual(retested["status"], "relapsed")
        self.assertEqual(retested["status_cn"], "复发重开")


class TestReportsV21AndApiV29(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        self.db.apply_migrations()
        _seed_virtual_tenant(self.db)
        self.token_store = {
            "tok_admin": {"tenant_id": "t_demo", "user_id": "usr_admin", "role": "admin"},
            "tok_exp_l4": {"tenant_id": "t_demo", "user_id": "exp_l4", "role": "expert"},
            "tok_exp_l3": {"tenant_id": "t_demo", "user_id": "exp_l3", "role": "expert"},
            "tok_exp_rev": {"tenant_id": "t_demo", "user_id": "exp_rev", "role": "expert"},
        }
        self.router = VocApiRouter(
            self.db, self.token_store, default_workspace_id="ws_demo", trust_client_quota_date=True
        )

    def tearDown(self) -> None:
        self.db.close()

    def test_v21_end_to_end_template1_and_template3_reports(self) -> None:
        self.assertEqual(len(REPORT_TEMPLATES), 8)
        catalog = get_price_catalog(self.db, item_category="report")
        self.assertEqual(len(catalog), 8)
        self.assertTrue(all(c["credits_price"] == 0 for c in get_price_catalog(self.db)))

        # Template 1: New Product Opportunity List (with raw PII injected in quotes to prove redaction)
        r1 = generate_and_publish_report(
            self.db,
            tenant_id="t_demo",
            workspace_id="ws_demo",
            template_code=1,
            tier="标准",
            payload={
                "candidates": [
                    {"opportunity_id": "opp_quiet", "name": "静音破壁机", "demand_gap": 0.55, "dissatisfaction_rate": 0.35, "total_count": 100, "dissatisfied_count": 35},
                    {"opportunity_id": "opp_glass", "name": "耐热玻璃杯", "demand_gap": 0.40, "dissatisfaction_rate": 0.28, "total_count": 100, "dissatisfied_count": 28},
                ],
                "quotes": [
                    {"voice_id": "v_raw", "author": "Alice", "content_redacted": "Email me at alice@test.com about Order 112-1234567-7654321"},
                ],
                "themes": [{"theme_id": "thm_thermal", "volume": 40, "negative_count": 18, "denominator": 100}],
            },
        )
        self.assertEqual(r1["publish_status"], "published")
        self.assertTrue(r1["app_artifact_pointer_id"].startswith("art_"))
        for sec in SIX_SECTION_KEYS:
            self.assertIn(sec, r1["body"]["sections"])
        assert_zero_pii(json.dumps(r1["body"], ensure_ascii=False))

        # Template 3: Monthly NPS & Competitor Benchmark Report (CR-03 mandatory disclaimer)
        r3 = generate_and_publish_report(
            self.db,
            tenant_id="t_demo",
            workspace_id="ws_demo",
            template_code=3,
            tier="深度",
            payload={
                "star_counts": {5: 65, 4: 15, 3: 10, 2: 5, 1: 5},
                "sentiment_counts": {"positive": 70, "neutral": 15, "negative": 15},
                "survey_anchor": {"promoters": 62, "passives": 23, "detractors": 15},
                "prev_nps": 40.0,
                "prev_n": 100,
                "quotes": [{"voice_id": "v_1", "content_redacted": "Great product overall!"}],
            },
        )
        self.assertEqual(r3["publish_status"], "published")
        self.assertTrue(r3["nps_estimate_disclaimer"])
        self.assertIn("估算值", r3["nps_estimate_disclaimer"])
        assert_zero_pii(json.dumps(r3["body"], ensure_ascii=False))

    def test_n11_usd_100pct_circuit_breaker(self) -> None:
        with self.assertRaises(BudgetCircuitBreakerError):
            generate_and_publish_report(
                self.db,
                tenant_id="t_demo",
                workspace_id="ws_demo",
                template_code=1,
                estimated_cost_usd=5.5,
                budget_limit_usd=5.0,
                payload={"candidates": [{"opportunity_id": "o1", "name": "Test", "demand_gap": 0.5, "dissatisfaction_rate": 0.3}]},
            )
        ledger = self.db.tenant_select("cost_ledger", tenant_id="t_demo", workspace_id="ws_demo")
        self.assertTrue(any(int(row["circuit_breaker_tripped"]) == 1 for row in ledger))

        # Via HTTP endpoint -> 402
        status, resp = self.router.handle_request(
            "POST",
            "/api/v1/workbench/reports/generate",
            headers={"Authorization": "Bearer tok_admin"},
            body={"template_code": 1, "estimated_cost_usd": 6.0, "budget_limit_usd": 5.0},
        )
        self.assertEqual(status, 402)
        self.assertEqual(resp["error"], "budget_circuit_breaker")

    def test_v29_a16_a20_auth_all_9_capabilities_rbac_and_101st_quota(self) -> None:
        # A16: 401 unauthenticated rejection
        st_unauth, _ = self.router.handle_request("GET", "/api/v1/workbench/overview")
        self.assertEqual(st_unauth, 401)
        st_bad_tok, _ = self.router.handle_request(
            "POST",
            "/api/v1/capabilities/voc.get_overview",
            headers={"Authorization": "Bearer invalid_token"},
        )
        self.assertEqual(st_bad_tok, 401)

        # Revoked expert grant -> 403
        st_rev, _ = self.router.invoke_capability(
            "voc.get_overview",
            headers={"Authorization": "Bearer tok_exp_rev"},
        )
        self.assertEqual(st_rev, 403)

        # V29: Invoke ALL 9 voc.* capabilities as Level 4 expert -> raw quotes hard-stripped!
        self.assertEqual(len(VOC_CAPABILITIES), 9)
        for cap in VOC_CAPABILITIES:
            st, data = self.router.invoke_capability(
                cap,
                headers={"Authorization": "Bearer tok_exp_l4"},
                params={"product_id": "prod_own_1", "quota_date": "2026-04-15"},
            )
            self.assertEqual(st, 200, f"Capability {cap} failed with {st}: {data}")
            dumped = json.dumps(data, ensure_ascii=False)
            self.assertNotIn('"quotes"', dumped, f"Level 4 leaked quotes in {cap}")
            self.assertNotIn('"evidences"', dumped, f"Level 4 leaked evidences in {cap}")
            self.assertNotIn('"content_redacted"', dumped, f"Level 4 leaked content_redacted in {cap}")

        # Level 3 expert scoped to prod_own_1: allowed for prod_own_1, 403 for prod_cmp_1
        st_l3_ok, data_l3 = self.router.invoke_capability(
            "voc.get_product_health",
            headers={"Authorization": "Bearer tok_exp_l3"},
            params={"product_id": "prod_own_1"},
        )
        self.assertEqual(st_l3_ok, 200)
        self.assertIn("quotes", data_l3)

        st_l3_deny, _ = self.router.invoke_capability(
            "voc.get_product_health",
            headers={"Authorization": "Bearer tok_exp_l3"},
            params={"product_id": "prod_cmp_1"},
        )
        self.assertEqual(st_l3_deny, 403)

        # Workbench action handoff
        st_ho, ho_resp = self.router.handle_request(
            "POST",
            "/api/v1/workbench/actions/handoff",
            headers={"Authorization": "Bearer tok_admin"},
            body={
                "product_id": "prod_own_1",
                "theme_id": "thm_thermal",
                "severity": "P0",
                "item_type": "risk",
                "title": "Urgent thermal cutoff redesign",
            },
        )
        self.assertEqual(st_ho, 201)
        self.assertEqual(ho_resp["status"], "pending_handoff")
        self.assertIn("sage_app_handoff_package", ho_resp)

        st_bad, bad_resp = self.router.handle_request(
            "POST",
            "/api/v1/workbench/actions/handoff",
            headers={"Authorization": "Bearer tok_admin"},
            body={
                "product_id": "prod_own_1",
                "severity": "P9",
                "item_type": "draft_email",
                "title": "Invalid handoff",
            },
        )
        self.assertEqual(st_bad, 400)
        self.assertEqual(bad_resp["error"], "bad_request")

        # A20: Daily 100-query quota enforcement on the 101st query
        quota_day = "2026-04-20"
        for i in range(100):
            st_q, q_resp = self.router.handle_request(
                "POST",
                "/api/v1/workbench/query",
                headers={"Authorization": "Bearer tok_admin"},
                body={"product_id": "prod_own_1", "quota_date": quota_day},
            )
            self.assertEqual(st_q, 200, f"Query {i + 1} unexpectedly failed: {q_resp}")

        # 101st query MUST be rejected with 429
        st_101, resp_101 = self.router.handle_request(
            "POST",
            "/api/v1/workbench/query",
            headers={"Authorization": "Bearer tok_admin"},
            body={"product_id": "prod_own_1", "quota_date": quota_day},
        )
        self.assertEqual(st_101, 429)
        self.assertEqual(resp_101["error"], "quota_exceeded")
        self.assertEqual(resp_101["daily_limit"], 100)


if __name__ == "__main__":
    unittest.main()
