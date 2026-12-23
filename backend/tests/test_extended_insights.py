"""Unit tests for data lineage separation, pure-real mode, extended scenarios, and deep diagnostics."""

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


class ExtendedInsightsAndLineageTest(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        seed_demo_database(self.db)
        # Insert extended real & calibrated fixtures into tenant_ws / ws_main
        with self.db.transaction() as conn:
            # 1) Pre-purchase Q&A ticket (empirical real)
            conn.execute(
                """INSERT INTO voices(
                    voice_id, tenant_id, workspace_id, product_id, source_domain,
                    platform, site, country_code, source_lang, locale,
                    occurred_at, rating, is_own_product, is_vine, journey_node,
                    content_redacted, translated_zh, translated_en,
                    pii_redacted_at, pii_findings_count, dedup_hash
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    "v_preqa_01", "tenant_ws", "ws_main", "prod_ws_01", "service_ticket",
                    "zendesk", "zendesk.com", "US", "en", "en-US",
                    "2026-12-09T10:00:00Z", None, 1, 0, "pre_purchase_qa",
                    "Does this bottle warmer fit wide-neck glass bottles?",
                    "这款温奶器适配宽口玻璃奶瓶吗？",
                    "Does this bottle warmer fit wide-neck glass bottles?",
                    "2026-12-09T10:01:00Z", 0, "hash_preqa_01",
                ),
            )
            # 2) Fulfillment anomaly voice (calibrated)
            conn.execute(
                """INSERT INTO voices(
                    voice_id, tenant_id, workspace_id, product_id, source_domain,
                    platform, site, country_code, source_lang, locale,
                    occurred_at, rating, is_own_product, is_vine, journey_node,
                    content_redacted, translated_zh, translated_en,
                    pii_redacted_at, pii_findings_count, dedup_hash
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    "v_flt_01", "tenant_ws", "ws_main", "prod_ws_01", "fulfillment",
                    "amazon", "amazon.com", "US", "en", "en-US",
                    "2026-12-08T10:00:00Z", None, 1, 0, None,
                    "[UPS_FBA · BCH_TEST_2511A] Outer carton crushed on arrival; lid cracked.",
                    "外箱到货压损，盖子裂开。",
                    "[UPS_FBA · BCH_TEST_2511A] Outer carton crushed on arrival; lid cracked.",
                    "2026-12-08T10:01:00Z", 0, "hash_flt_01",
                ),
            )
            # 3) Seller upload + seller_table_rows (D14, D23, D24, D27)
            for code in ("D14", "D23", "D24", "D27"):
                conn.execute(
                    """INSERT INTO seller_uploads(
                        upload_id, tenant_id, workspace_id, dataset_code, filename_redacted,
                        accepted_rows, rejected_rows, status, uploaded_by
                    ) VALUES (?,?,?,?,?,?,?,?,?)""",
                    (f"up_{code}", "tenant_ws", "ws_main", code, f"{code}.csv", 1, 0, "imported", "user_owner"),
                )
            conn.execute(
                """INSERT INTO seller_table_rows(row_id, tenant_id, workspace_id, upload_id, dataset_code, sku, payload_json)
                   VALUES (?,?,?,?,?,?,?)""",
                (
                    "sr_d14_1", "tenant_ws", "ws_main", "up_D14", "D14", "B0WS000001",
                    json.dumps({"nps_score": 9, "nps_segment": "promoter", "comment": "Great travel warmer"}),
                ),
            )
            conn.execute(
                """INSERT INTO seller_table_rows(row_id, tenant_id, workspace_id, upload_id, dataset_code, sku, payload_json)
                   VALUES (?,?,?,?,?,?,?)""",
                (
                    "sr_d14_2", "tenant_ws", "ws_main", "up_D14", "D14", "B0WS000001",
                    json.dumps({"nps_score": 3, "nps_segment": "detractor", "comment": "Leaks easily"}),
                ),
            )
            conn.execute(
                """INSERT INTO seller_table_rows(row_id, tenant_id, workspace_id, upload_id, dataset_code, sku, payload_json)
                   VALUES (?,?,?,?,?,?,?)""",
                (
                    "sr_d24_1", "tenant_ws", "ws_main", "up_D24", "D24", "B0WS000001",
                    json.dumps({"unit_cost": 40.0, "return_handling_cost": 12.0, "warranty_cost": 45.0, "currency": "USD", "effective_date": "2026-12-01"}),
                ),
            )
            conn.execute(
                """INSERT INTO seller_table_rows(row_id, tenant_id, workspace_id, upload_id, dataset_code, sku, payload_json)
                   VALUES (?,?,?,?,?,?,?)""",
                (
                    "sr_d27_1", "tenant_ws", "ws_main", "up_D27", "D27", "B0WS000001",
                    json.dumps({"batch_id": "BCH_TEST_2511A", "production_date": "2026-11-01", "factory_name": "Line1", "quantity": 1000, "defect_rate": 0.12}),
                ),
            )
            # 4) AI visibility prompt + 3 runs (>= 2/3 mentioned -> 100%)
            conn.execute(
                """INSERT INTO ai_visibility_prompts(prompt_id, tenant_id, workspace_id, category, prompt_index, prompt_text)
                   VALUES ('pr_1', 'tenant_ws', 'ws_main', 'buying', 1, 'Best portable bottle warmer?')"""
            )
            for idx in (1, 2, 3):
                conn.execute(
                    """INSERT INTO ai_visibility_runs(run_id, tenant_id, workspace_id, product_id, prompt_id, platform, run_number, status)
                       VALUES (?, 'tenant_ws', 'ws_main', 'prod_ws_01', 'pr_1', 'chatgpt', ?, 'completed')""",
                    (f"run_{idx}", idx),
                )
                conn.execute(
                    """INSERT INTO ai_visibility_answers(answer_id, tenant_id, workspace_id, run_id, raw_answer_redacted, brand_mentioned, brand_cited)
                       VALUES (?, 'tenant_ws', 'ws_main', ?, 'Recommended warmer.', 1, 1)""",
                    (f"ans_{idx}", f"run_{idx}"),
                )
            # 5) Ad search terms (D13)
            conn.execute(
                """INSERT INTO oauth_connections(connection_id, tenant_id, workspace_id, platform, shop_account_id, kms_token_ref, status)
                   VALUES ('conn_ads_1', 'tenant_ws', 'ws_main', 'amazon_ads', 'prof_1', 'kms_ref', 'connected')"""
            )
            conn.execute(
                """INSERT INTO ad_search_term_rows(
                    row_id, tenant_id, workspace_id, connection_id, profile_id, report_id,
                    ad_product, report_date, campaign_id, ad_group_id, keyword_id,
                    search_term_redacted, search_term_hash, impressions, clicks, cost, purchases, sales, currency
                ) VALUES
                (
                    'ad_1', 'tenant_ws', 'ws_main', 'conn_ads_1', 'prof_1', 'rep_1',
                    'SPONSORED_PRODUCTS', '2026-12-09', 'camp_1', 'ag_1', 'kw_1',
                    'leak proof bottle warmer', 'h_ad_1', 2000, 120, 180.0, 2, 120.0, 'USD'
                ),
                (
                    'ad_2', 'tenant_ws', 'ws_main', 'conn_ads_1', 'prof_1', 'rep_1',
                    'SPONSORED_PRODUCTS', '2026-12-09', 'camp_1', 'ag_1', 'kw_2',
                    'portable travel warmer', 'h_ad_2', 1800, 100, 30.0, 20, 300.0, 'USD'
                )"""
            )

        self.manifest = {
            "datasets": [
                {"dataset_code": "D01_OWN", "source_category": "100%_real_empirical", "rows": 38, "target_tables": ["voices(source_domain='review')"]},
                {"dataset_code": "D18_ZENDESK", "source_category": "100%_real_empirical", "rows": 5, "target_tables": ["voices(source_domain='service_ticket')"]},
                {"dataset_code": "FULFILLMENT", "source_category": "calibrated_derived_from_priors", "rows": 1, "target_tables": ["voices(source_domain='fulfillment')"]},
                {"dataset_code": "D13", "source_category": "calibrated_derived_from_priors", "rows": 1, "target_tables": ["ad_search_term_rows"]},
                {"dataset_code": "D14", "source_category": "calibrated_derived_from_priors", "rows": 2, "target_tables": ["seller_table_rows"]},
                {"dataset_code": "D24", "source_category": "calibrated_derived_from_priors", "rows": 1, "target_tables": ["seller_table_rows"]},
                {"dataset_code": "D27", "source_category": "calibrated_derived_from_priors", "rows": 1, "target_tables": ["seller_table_rows"]},
                {"dataset_code": "D34", "source_category": "calibrated_derived_from_priors", "rows": 3, "target_tables": ["ai_visibility_runs"]},
            ]
        }
        self.router = VocApiRouter(
            self.db,
            {"tok": {"tenant_id": "tenant_ws", "workspace_id": "ws_main", "user_id": "user_owner", "role": "admin"}},
            lineage_manifest=self.manifest,
        )
        self.hdrs = {"Authorization": "Bearer tok"}

    def test_lineage_full_vs_real_only_modes(self) -> None:
        # PRD v1.2 【待定-01】: Formal default (and even data_mode=full without hidden preview flag) MUST stay 100% real_only
        st_def, ov_def = self.router.handle_request("GET", "/api/v1/workbench/overview", headers=self.hdrs)
        self.assertEqual(st_def, 200)
        self.assertEqual(ov_def["data_lineage"]["active_mode"], "real_only")
        self.assertFalse(ov_def["data_lineage"]["debug_preview_active"])
        self.assertFalse(ov_def["extended_scenarios"]["logistics"]["connected"])
        self.assertFalse(ov_def["extended_scenarios"]["ai_visibility"]["connected"])
        # Zendesk pre-purchase tickets MUST NOT double-count as an independent connected Q&A channel
        self.assertFalse(ov_def["extended_scenarios"]["qa"]["connected"])
        self.assertEqual(ov_def["extended_scenarios"]["qa"]["pre_purchase_ticket_count"], 1)
        self.assertIsNone(ov_def["financial_loss"])
        self.assertFalse(ov_def["ads_pain_cross"]["available"])

        # Non-prod hidden preview (?debug_preview=calibrated) unlocks calibrated tables for internal acceptance
        st_f, ov_f = self.router.handle_request(
            "GET", "/api/v1/workbench/overview", headers=self.hdrs, query_params={"debug_preview": "calibrated"}
        )
        self.assertEqual(st_f, 200)
        self.assertTrue(ov_f["data_lineage"]["has_calibrated_derived"])
        self.assertEqual(ov_f["data_lineage"]["active_mode"], "calibrated_debug")
        self.assertTrue(ov_f["data_lineage"]["debug_preview_active"])
        self.assertTrue(ov_f["extended_scenarios"]["logistics"]["connected"])
        self.assertTrue(ov_f["extended_scenarios"]["logistics"]["is_calibrated"])
        self.assertFalse(ov_f["extended_scenarios"]["qa"]["connected"])
        self.assertEqual(ov_f["extended_scenarios"]["qa"]["pre_purchase_ticket_count"], 1)
        self.assertFalse(ov_f["extended_scenarios"]["qa"]["is_calibrated"])
        self.assertTrue(ov_f["extended_scenarios"]["ai_visibility"]["connected"])
        self.assertEqual(ov_f["extended_scenarios"]["ai_visibility"]["visibility_rate_pct"], 100.0)
        self.assertIsNotNone(ov_f["financial_loss"])
        self.assertTrue(ov_f["ads_pain_cross"]["available"])
        self.assertLess(ov_def["total_voices"], ov_f["total_voices"])

    def test_product_extended_diagnostics_and_report_hydration(self) -> None:
        st, det = self.router.handle_request(
            "GET", "/api/v1/workbench/products/prod_ws_01", headers=self.hdrs, query_params={"debug_preview": "calibrated"}
        )
        self.assertEqual(st, 200)
        ed = det["extended_diagnostics"]
        self.assertTrue(ed["batch_anomalies"]["available"])
        self.assertTrue(ed["logistics_matrix"]["available"])
        self.assertEqual(ed["logistics_matrix"]["rows"][0]["carrier"], "UPS（FBA 配送）")
        self.assertIsNotNone(ed["survey_nps"])
        self.assertEqual(ed["survey_nps"]["samples"], 2)
        self.assertIsNotNone(ed["financial_loss"])
        self.assertGreater(ed["financial_loss"]["estimated_total_loss"], 0)
        self.assertTrue(ed["ads_pain_cross"]["available"])
        self.assertEqual(ed["ads_pain_cross"]["leak_terms"][0]["linked_theme_id"], "THM-PQ-10")

        # Report #8 hydrates period_b_runs cleanly in hidden preview mode
        st_r8, r8 = self.router.handle_request(
            "POST",
            "/api/v1/workbench/reports/generate",
            headers=self.hdrs,
            body={"template_code": 8, "debug_preview": "calibrated"},
        )
        self.assertEqual(st_r8, 200)
        disclaimers = "\n".join(r8["body"]["sections"]["口径与局限声明"]["disclaimers"])
        self.assertIn("8/8 项", disclaimers)
        self.assertIn("内部演示预览模式", disclaimers)


if __name__ == "__main__":
    unittest.main()
