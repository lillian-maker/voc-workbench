"""Comprehensive PRD v1.2 Phase 1 (P0 Core Data Foundation & Caliber Freeze) verification suite."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.api.server import VocApiRouter
from backend.core.db import Database
from backend.core.pii import redact_pii
from backend.core.text_clean import (
    detect_language_code,
    has_star_sentiment_conflict,
    hash_order_id,
    is_textless_order_log,
    normalize_voice_text,
)
from backend.core.voc_config import (
    BRAND_COMPLIANCE_P1_THEME_IDS,
    P0_HARDWARE_SAFETY_THEME_IDS,
    classify_theme_polarity,
)
from backend.core.publish_gates import PublishGateError
from backend.reports.engine import generate_and_publish_report, run_report_publish_self_checks_v12
from backend.run_server import seed_demo_database


class PrdV12FoundationTests(unittest.TestCase):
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
                    "user_id": "user_owner",
                    "role": "admin",
                }
            },
        )
        self.hdrs = {"Authorization": "Bearer tok_admin"}

    def tearDown(self) -> None:
        self.db.close()

    def _get(self, path: str, query=None):
        return self.router.handle_request("GET", path, headers=self.hdrs, query_params=query or {})

    def _post(self, path: str, body=None):
        return self.router.handle_request("POST", path, headers=self.hdrs, body=body or {})

    # 1. PII false-positive elimination + real PII/order_id redaction
    def test_pii_address_regex_zero_false_positives_and_real_redaction(self) -> None:
        safe_phrases = [
            "The drain hose works great and never leaks.",
            "Fits 4 bottles plus all pump parts inside.",
            "Takes 20 min steaming and 10 min drying cycle.",
            "Hält 72 Stunden steril, absolut zuverlässig!",
            "Ich gebe 5 von 5 Sternen für dieses Gerät.",
            "Works well with 4 Dr. Browns wide-neck bottles.",
            "Stopped working after 3 months. I love how quiet it was.",
            "No plastic smell at all, still works great after 6 months.",
            "Easy 5 stars from our family!",
            "Order reference ordh_abcdef1234567890 is already hashed.",
        ]
        for text in safe_phrases:
            redacted, hits = redact_pii(text)
            self.assertNotIn("[地址]", redacted, f"False-positive address hit on: {text} -> {redacted}")
            self.assertEqual(hits, 0, f"Unexpected PII hit count on: {text} -> {redacted}")
            self.assertEqual(redacted, text)

        # Real addresses and plaintext order_ids MUST still be redacted
        r_addr, h_addr = redact_pii("Shipped to 123 Main Street and 456 Oak Ave yesterday.")
        self.assertIn("[地址]", r_addr)
        self.assertGreaterEqual(h_addr, 2)

        r_ord, h_ord = redact_pii("Customer order ord_ws01_98765432 had a broken lid.")
        self.assertNotIn("ord_ws01_98765432", r_ord)
        self.assertIn("[订单号]", r_ord)
        self.assertEqual(h_ord, 1)

    # 2. Text normalization, language detection & star-sentiment conflict
    def test_text_cleaning_and_content_driven_language_detection(self) -> None:
        raw = (
            "Subject: Warranty claim\n"
            "From: buyer@example.com\n"
            "======\n"
            "Used for 3 months.I noticed a leak.\n"
            "Attached: IMG_4021.HEIC, Invoice_8812.pdf, 影片_01.mov\n"
        )
        cleaned = normalize_voice_text(raw)
        self.assertNotIn("Subject:", cleaned)
        self.assertNotIn("======", cleaned)
        self.assertNotIn("IMG_4021.HEIC", cleaned)
        self.assertNotIn("Invoice_8812.pdf", cleaned)
        self.assertNotIn("影片_01.mov", cleaned)
        self.assertIn("months. I noticed", cleaned)

        self.assertEqual(detect_language_code("Das Gerät ist sehr leise und hält alles sauber.")[0], "de")
        self.assertEqual(detect_language_code("Très facile à utiliser et silencieux pour nettoyer.")[0], "fr")
        self.assertEqual(detect_language_code("とても使いやすくて静かです。毎日使っています。")[0], "ja")
        self.assertEqual(detect_language_code("Väldigt bra produkt och enkel att använda varje dag.")[0], "sv")
        self.assertEqual(detect_language_code("Zeer tevreden met dit apparaat, werkt uitstekend.")[0], "nl")
        self.assertEqual(detect_language_code("Bardzo dobry produkt, łatwy w obsłudze.")[0], "pl")
        self.assertEqual(detect_language_code("清洗很干净，噪音很小，非常满意。")[0], "zh")
        self.assertEqual(detect_language_code("Works smoothly every day without any issues.")[0], "en")

        self.assertTrue(is_textless_order_log("Amazon order ord_ws01_000123 status=Shipped"))
        self.assertFalse(is_textless_order_log("The machine stopped drying after two weeks."))

        self.assertTrue(has_star_sentiment_conflict(5, "negative"))
        self.assertTrue(has_star_sentiment_conflict(1, "positive"))
        self.assertFalse(has_star_sentiment_conflict(5, "positive"))
        self.assertFalse(has_star_sentiment_conflict(None, "negative"))

        h1 = hash_order_id("tenant_ws", "ord_ws01_000123")
        self.assertTrue(h1.startswith("ordh_"))
        self.assertNotIn("ord_ws01_000123", h1)

    # 3. Physical separation of voices vs orders + return rate denominator
    def test_orders_physical_separation_and_return_rate_denominator(self) -> None:
        voices_before = self.db.fetch_one("SELECT COUNT(*) AS c FROM voices")["c"]
        csv_text = (
            "amazon-order-id,sku,purchase-date,order-status\n"
            "ord_live_000111,B0WS000001,2026-12-01,Shipped\n"
            "ord_live_000222,B0WS000001,2026-12-02,Shipped\n"
            "ord_live_000333,B0WS000001,2026-12-03,Cancelled\n"
        )
        st, up = self._post(
            "/api/v1/workbench/uploads",
            {"dataset_code": "D09", "filename": "orders_dec.csv", "csv_text": csv_text},
        )
        self.assertEqual(st, 201, up)
        self.assertEqual(up["accepted_rows"], 3)

        # 0 order logs leaked into voices; all 3 stored in orders with hashed order_id_hash
        voices_after = self.db.fetch_one("SELECT COUNT(*) AS c FROM voices")["c"]
        self.assertEqual(voices_before, voices_after)
        order_rows = self.db.fetch_all("SELECT order_id_hash, order_status FROM orders")
        self.assertEqual(len(order_rows), 3)
        for row in order_rows:
            self.assertTrue(row["order_id_hash"].startswith("ordh_"))
            self.assertNotIn("ord_live_", row["order_id_hash"])

        # Product detail return_rate_pct uses valid (non-cancelled) orders count = 2
        st_d, det = self._get("/api/v1/workbench/products/prod_ws_01")
        self.assertEqual(st_d, 200)
        self.assertEqual(det["product"]["return_rate_denominator"], 2)
        self.assertIsNotNone(det["product"]["return_rate_pct"])

        # Withdrawing upload purges orders cleanly and restores return_rate_pct to None
        st_w, wd = self._post(f"/api/v1/workbench/uploads/{up['upload_id']}/withdraw", {})
        self.assertEqual(st_w, 200, wd)
        self.assertEqual(wd["removed_rows"], 3)
        self.assertEqual(self.db.fetch_one("SELECT COUNT(*) AS c FROM orders")["c"], 0)
        _, det2 = self._get("/api/v1/workbench/products/prod_ws_01")
        self.assertIsNone(det2["product"]["return_rate_pct"])

    # 4. Unique Labeled Voices denominator & 100% closed parentheses
    def test_unique_labeled_voices_denominator_and_closed_parentheses(self) -> None:
        _, ov0 = self._get("/api/v1/workbench/overview", {"all": "1"})
        base_denom = ov0["own_countable_voices_count"]

        # Attach 2 extra theme labels onto an ALREADY-labeled voice -> unique labeled voice count MUST NOT change!
        existing = self.db.fetch_one(
            "SELECT voice_id FROM voices WHERE product_id = 'prod_ws_01' AND source_domain = 'review' LIMIT 1"
        )
        with self.db.transaction():
            for idx, tid in enumerate(("THM-UD-07", "THM-PQ-11"), start=1):
                self.db.execute(
                    "INSERT INTO label_results (label_id, tenant_id, workspace_id, voice_id, theme_id, sentiment, confidence, label_method, is_countable) "
                    "VALUES (?, 'tenant_ws', 'ws_main', ?, ?, 'negative', 0.92, 'model', 1)",
                    (f"lbl_multi_{idx}", existing["voice_id"], tid),
                )

        _, ov1 = self._get("/api/v1/workbench/overview", {"all": "1"})
        self.assertEqual(ov1["own_countable_voices_count"], base_denom)
        for f in ov1["findings"]:
            if f["product_id"] == "prod_ws_01":
                self.assertEqual(f["denominator"], base_denom)

        # Parenthesis breakdown closure
        bd = ov1["own_sample_breakdown"]
        lab = bd["labeled"]
        self.assertEqual(lab["total"], lab["public_total"] + lab["private_total"])
        self.assertEqual(lab["public_total"], sum(x["count"] for x in lab["public_by_domain"]))
        self.assertEqual(lab["private_total"], sum(x["count"] for x in lab["private_by_domain"]))
        self.assertEqual(bd["labeled_countable"], base_denom)

        # Overview channel dropdown strictly own-scoped
        sources = {s["domain"]: s["count"] for s in ov1["available_filters"]["sources"]}
        self.assertEqual(sources["review"], ov1["own_review_voices_count"])

    # 5. P0 Hardware Safety Whitelist, Brand Compliance P1 Routing, P0 Non-Crowding & Counter-Quote Exemption
    def test_p0_hardware_whitelist_brand_p1_routing_non_crowding_and_counter_exempt(self) -> None:
        self.assertEqual(P0_HARDWARE_SAFETY_THEME_IDS, frozenset({"THM-PQ-01", "THM-PQ-02", "THM-PQ-03"}))
        self.assertIn("THM-ME-07", BRAND_COMPLIANCE_P1_THEME_IDS)

        with self.db.transaction():
            # Add 2 more P0 hardware safety themes (total 3 P0 themes) + 1 Brand Compliance theme (THM-ME-07)
            extra = [
                ("v_p0_sharp", "THM-PQ-02", "Sharp plastic edge cut my finger.", "塑料边缘锋利划伤手指。"),
                ("v_p0_odor", "THM-PQ-03", "Strong toxic chemical smell when heated.", "加热时有刺鼻化学塑料异味。"),
                ("v_brand_01", "THM-ME-07", "Worried this might be a fake white-label copy.", "怀疑不是正品，像贴牌白牌货。"),
                ("v_brand_02", "THM-ME-07", "Price gap makes me question authenticity.", "价差太大怀疑正品可靠性。"),
            ]
            for vid, tid, orig, zh in extra:
                self.db.execute(
                    "INSERT INTO voices (voice_id, tenant_id, workspace_id, product_id, platform, site, source_domain, source_lang, country_code, rating, content_redacted, translated_zh, occurred_at, pii_redacted_at, dedup_hash) "
                    "VALUES (?, 'tenant_ws', 'ws_main', 'prod_ws_01', 'amazon', 'amazon.com', 'review', 'en', 'US', 1, ?, ?, '2026-12-10T10:00:00Z', '2026-12-10T10:00:00Z', ?)",
                    (vid, orig, zh, f"dh_{vid}"),
                )
                self.db.execute(
                    "INSERT INTO label_results (label_id, tenant_id, workspace_id, voice_id, theme_id, sentiment, confidence, label_method, is_countable) "
                    "VALUES (?, 'tenant_ws', 'ws_main', ?, ?, 'negative', 0.95, 'model', 1)",
                    (f"lbl_{vid}", vid, tid),
                )

        # Default overview (include_all=False): ALL 3 hardware P0s pinned AND >= 3 regular risks still shown!
        _, ov_def = self._get("/api/v1/workbench/overview")
        urgent_def = [f for f in ov_def["findings"] if f["layer"] == "urgent"]
        p0_def = [f for f in urgent_def if f["is_safety"]]
        reg_def = [f for f in urgent_def if not f["is_safety"]]
        self.assertEqual(len(p0_def), 3)
        self.assertGreaterEqual(len(reg_def), 3)

        # KPI 1 safety pills: max 3, short_name <= 6 chars, NEVER '其他具体问题反馈'
        pills = ov_def["kpi_pulse"]["p0_safety_pills"]
        self.assertEqual(len(pills), 3)
        for pill in pills:
            self.assertIsInstance(pill, str)
            self.assertLessEqual(len(pill), 6)
            self.assertNotIn("其他", pill)

        # Check all findings for THM-ME-07 routing + P0 counter-quote exemption
        _, ov_all = self._get("/api/v1/workbench/overview", {"all": "1"})
        by_tid = {(f["layer"], f["theme_id"]): f for f in ov_all["findings"]}
        brand_f = by_tid[("urgent", "THM-ME-07")]
        self.assertFalse(brand_f["is_safety"])
        self.assertTrue(brand_f["is_brand_compliance"])
        self.assertEqual(brand_f["priority"], "P1")
        self.assertEqual(brand_f["handoff_target"], "品牌增长与详情页专家")

        for tid in ("THM-PQ-01", "THM-PQ-02", "THM-PQ-03"):
            p0_f = by_tid[("urgent", tid)]
            self.assertTrue(p0_f["counter_quotes_exempt"])
            self.assertEqual(p0_f["counter_quotes"], [])
        self.assertFalse(brand_f["counter_quotes_exempt"])
        self.assertGreater(len(brand_f["counter_quotes"]), 0)

    # 6. Unified 3-state polarity state machine + same-screen lead quote dedup
    def test_unified_polarity_state_machine_and_same_screen_quote_dedup(self) -> None:
        # Pure advantage: 80% pos, 20% neg (<= 25%), pos >= 5
        p_pure = classify_theme_polarity(20, 5, 0, workspace_labeled_total=500)
        self.assertEqual(p_pure["state"], "pure_advantage")
        self.assertTrue(p_pure["is_pure_advantage"])
        self.assertFalse(p_pure["is_polarized"])

        # Polarized: 60% pos, 40% neg (both >= 30%)
        p_pol = classify_theme_polarity(12, 8, 0, workspace_labeled_total=500)
        self.assertEqual(p_pol["state"], "polarized")
        self.assertFalse(p_pol["is_pure_advantage"])
        self.assertTrue(p_pol["is_polarized"])

        # High negative (64.3% neg, 35.7% pos -> polarized, NEVER pure_advantage!)
        p_high_neg = classify_theme_polarity(25, 45, 0, workspace_labeled_total=500)
        self.assertFalse(p_high_neg["is_pure_advantage"])
        self.assertEqual(p_high_neg["state"], "polarized")

        # Pure weakness: 14.3% pos, 85.7% neg -> weakness (NEVER pure_advantage!)
        p_weak = classify_theme_polarity(10, 60, 0, workspace_labeled_total=500)
        self.assertEqual(p_weak["state"], "weakness")
        self.assertFalse(p_weak["is_pure_advantage"])

        # 95.9% positive (70 pos, 3 neg) -> pure_advantage, NEVER mis-labeled polarized!
        p_high = classify_theme_polarity(70, 3, 0, workspace_labeled_total=500)
        self.assertEqual(p_high["state"], "pure_advantage")
        self.assertFalse(p_high["is_polarized"])

        # Same-screen lead quote deduplication across Section 1 & Section 2
        _, ov = self._get("/api/v1/workbench/overview")
        lead_ids = [f["quotes"][0]["voice_id"] for f in ov["findings"] if f.get("quotes")]
        self.assertEqual(len(lead_ids), len(set(lead_ids)), f"Duplicate lead quote across overview cards: {lead_ids}")

    # 7. Large-sample full-aggregate-then-paginate on /query AND Tab 3 /products/:id
    def test_large_sample_full_aggregate_then_paginate_query_and_tab3(self) -> None:
        with self.db.transaction():
            for i in range(75):
                vid = f"v_bulk_1s_{i:03d}"
                self.db.execute(
                    "INSERT INTO voices (voice_id, tenant_id, workspace_id, product_id, platform, site, source_domain, source_lang, country_code, rating, content_redacted, translated_zh, occurred_at, pii_redacted_at, dedup_hash) "
                    "VALUES (?, 'tenant_ws', 'ws_main', 'prod_ws_01', 'amazon', 'amazon.com', 'review', 'en', 'US', 1, ?, ?, '2026-12-09T09:00:00Z', '2026-12-09T09:00:00Z', ?)",
                    (vid, f"Unit failed with error code E{i:02d}.", f"机器报错故障 E{i:02d}。", f"dh_{vid}"),
                )
                self.db.execute(
                    "INSERT INTO label_results (label_id, tenant_id, workspace_id, voice_id, theme_id, sentiment, confidence, label_method, is_countable) "
                    "VALUES (?, 'tenant_ws', 'ws_main', ?, 'THM-PQ-05', 'negative', 0.91, 'model', 1)",
                    (f"lbl_bulk_1s_{i:03d}", vid),
                )
            for j in range(12):
                vid = f"v_bulk_unr_{j:02d}"
                self.db.execute(
                    "INSERT INTO voices (voice_id, tenant_id, workspace_id, product_id, platform, site, source_domain, source_lang, country_code, rating, content_redacted, translated_zh, occurred_at, pii_redacted_at, dedup_hash) "
                    "VALUES (?, 'tenant_ws', 'ws_main', 'prod_ws_01', 'zendesk', 'zendesk.com', 'service_ticket', 'en', 'US', NULL, ?, ?, '2026-12-09T11:00:00Z', '2026-12-09T11:00:00Z', ?)",
                    (vid, f"Support ticket #{j} asking for replacement part.", f"售后工单 #{j} 申请配件更换。", f"dh_{vid}"),
                )
                self.db.execute(
                    "INSERT INTO label_results (label_id, tenant_id, workspace_id, voice_id, theme_id, sentiment, confidence, label_method, is_countable) "
                    "VALUES (?, 'tenant_ws', 'ws_main', ?, 'THM-CS-03', 'negative', 0.90, 'model', 1)",
                    (f"lbl_bulk_unr_{j:02d}", vid),
                )

        # /query full aggregation (> 50 matches, NEVER truncated at 50!)
        st1, p1 = self._post(
            "/api/v1/workbench/query",
            {"query": "1星差评", "product_scope": "own", "rating": 1, "page": 1, "page_size": 50},
        )
        self.assertEqual(st1, 200)
        self.assertGreaterEqual(p1["total_matched"], 75)
        self.assertEqual(p1["aggregations"]["total_matched"], p1["total_matched"])
        self.assertEqual(len(p1["quotes"]), 50)
        self.assertGreaterEqual(p1["total_pages"], 2)
        self.assertTrue(p1["has_more"])

        st2, p2 = self._post(
            "/api/v1/workbench/query",
            {"query": "1星差评", "product_scope": "own", "rating": 1, "page": 2, "page_size": 50},
        )
        self.assertEqual(st2, 200)
        self.assertEqual(p2["total_matched"], p1["total_matched"])
        ids_p1 = {q["voice_id"] for q in p1["quotes"]}
        ids_p2 = {q["voice_id"] for q in p2["quotes"]}
        self.assertTrue(ids_p1.isdisjoint(ids_p2))
        self.assertEqual(len(ids_p1) + len(ids_p2), p1["total_matched"])

        # /query rating="unrated"
        stu, pu = self._post(
            "/api/v1/workbench/query",
            {"query": "无星级工单", "product_scope": "own", "rating": "unrated", "page": 1, "page_size": 50},
        )
        self.assertEqual(stu, 200)
        self.assertGreaterEqual(pu["total_matched"], 12)
        self.assertTrue(all(q["rating"] is None for q in pu["quotes"]))

        # Tab 3 server-side pagination on /products/prod_ws_01
        std1, d1 = self._get(
            "/api/v1/workbench/products/prod_ws_01",
            {"quote_rating": "1", "quote_page": "1", "quote_page_size": "25"},
        )
        self.assertEqual(std1, 200)
        self.assertGreaterEqual(d1["filtered_quotes_count"], 75)
        self.assertEqual(len(d1["quotes"]), 25)
        self.assertGreaterEqual(d1["quote_total_pages"], 3)

        std2, d2 = self._get(
            "/api/v1/workbench/products/prod_ws_01",
            {"quote_rating": "1", "quote_page": "2", "quote_page_size": "25"},
        )
        self.assertEqual(std2, 200)
        self.assertTrue({q["voice_id"] for q in d1["quotes"]}.isdisjoint({q["voice_id"] for q in d2["quotes"]}))

    # 8. Report Engine 8 Hard-Block Self-Checks (PASS + ALL 8 HARD_BLOCK failure tests + 0 credits on block)
    def test_report_v12_all_8_hard_block_checks_pass_and_fail_zero_credits(self) -> None:
        def _clean_body():
            return {
                "title": "月度 NPS 与竞品对标报告",
                "template_code": 3,
                "sections": {
                    "结论摘要": {"summary": "本品公开评论 38 条，综合估算 NPS 为 -26.3，首要风险「核心功能失效与故障」负面提及率 14.58%。"},
                    "关键发现与数据口径": {
                        "own_total_samples": 48,
                        "own_unique_labeled_samples": 48,
                        "channel_breakdown": [{"domain": "review", "count": 38}, {"domain": "return", "count": 10}],
                        "findings": [
                            {
                                "title": "核心功能失效与故障",
                                "title_cn": "核心功能失效与故障 · 负面提及率",
                                "metric_label": "核心功能失效与故障 · 负面提及率",
                                "five_tuple": {
                                    "metric_name": "core_negative_rate",
                                    "value": 0.1458,
                                    "numerator": 7,
                                    "denominator": 48,
                                    "ci_low": 0.07,
                                    "ci_high": 0.27,
                                    "time_window": "全部时间",
                                    "caliber": "unique_labeled_voices",
                                },
                            }
                        ],
                    },
                    "重点主题与原话": {
                        "themes_by_volume": [{"theme_id": "THM-PQ-05", "name_cn": "核心功能失效与故障", "volume": 7, "negative_count": 7, "denominator": 48, "severity_rate": 0.1458}],
                        "themes_by_severity_rate": [{"theme_id": "THM-PQ-05", "name_cn": "核心功能失效与故障", "volume": 7, "negative_count": 7, "denominator": 48, "severity_rate": 0.1458}],
                        "quotes": [
                            {
                                "voice_id": "v_01",
                                "product_title": "主力本品",
                                "source_domain": "review",
                                "source_domain_cn": "公开评论",
                                "platform_label": "Amazon US",
                                "country_code": "US",
                                "occurred_at": "2026-12-10",
                                "rating": 1,
                                "content_redacted": "Stopped heating after a week.",
                                "translated_zh": "使用一周后无法加热。",
                            }
                        ],
                    },
                    "竞品与市场对照": {
                        "对标口径": "公开评论同口径 · 竞品中位数",
                        "基准统计方式": "竞品中位数",
                        "本品样本数": 38,
                        "竞品样本数": 120,
                        "竞品星级中位": 4.2,
                    },
                    "建议动作包": {
                        "actions": [{"title": "优先排查核心功能失效批次", "priority": "P1", "target_owner": "product_rd"}]
                    },
                    "口径与局限声明": {"disclaimers": ["去重原话级分母"]},
                },
            }

        base_ctx = {
            "strict_v12_checks": True,
            "expected_own_denominator": 48,
            "total_workspace_samples": 168,
            "expected_own_public_samples": 38,
            "has_p0_or_high_risk": True,
        }

        # PASS baseline
        ok = run_report_publish_self_checks_v12(_clean_body(), base_ctx)
        self.assertTrue(ok["passed"], ok["failed_checks"])
        self.assertEqual(len(ok["checks"]), 8)

        # R1: Own/competitor mix in Section 2 (denominator 168 instead of own 48)
        b1 = _clean_body()
        b1["sections"]["关键发现与数据口径"]["findings"][0]["five_tuple"]["denominator"] = 168
        r1 = run_report_publish_self_checks_v12(b1, base_ctx)
        self.assertFalse(r1["passed"])
        self.assertIn("R1_NO_OWN_COMP_MIX", r1["failed_codes"])

        # R2: Cross-section closure (channel sum != own_total_samples)
        b2 = _clean_body()
        b2["sections"]["关键发现与数据口径"]["own_total_samples"] = 99
        r2 = run_report_publish_self_checks_v12(b2, base_ctx)
        self.assertFalse(r2["passed"])
        self.assertIn("R2_CROSS_SECTION_CLOSURE", r2["failed_codes"])

        # R3: Incomplete five-tuple (missing caliber)
        b3 = _clean_body()
        b3["sections"]["关键发现与数据口径"]["findings"][0]["five_tuple"]["caliber"] = ""
        r3 = run_report_publish_self_checks_v12(b3, base_ctx)
        self.assertFalse(r3["passed"])
        self.assertIn("R3_FIVE_TUPLE_COMPLETE", r3["failed_codes"])

        # R4: Competitor mean instead of median
        b4 = _clean_body()
        b4["sections"]["竞品与市场对照"] = {"竞品平均星级": 4.43}
        r4 = run_report_publish_self_checks_v12(b4, base_ctx)
        self.assertFalse(r4["passed"])
        self.assertIn("R4_COMPETITOR_MEDIAN_PUBLIC", r4["failed_codes"])

        # R5: Non-quantitative empty/hollow summary
        b5 = _clean_body()
        b5["sections"]["结论摘要"]["summary"] = "整体表现一般，后续持续关注。"
        r5 = run_report_publish_self_checks_v12(b5, base_ctx)
        self.assertFalse(r5["passed"])
        self.assertIn("R5_NON_EMPTY_QUANT_SUMMARY", r5["failed_codes"])

        # R6: Empty action pack when P0/high risk exists
        b6 = _clean_body()
        b6["sections"]["建议动作包"]["actions"] = []
        r6 = run_report_publish_self_checks_v12(b6, base_ctx)
        self.assertFalse(r6["passed"])
        self.assertIn("R6_NON_EMPTY_ACTION_PACK", r6["failed_codes"])

        # R7: Foreign quote missing Chinese translation
        b7 = _clean_body()
        b7["sections"]["重点主题与原话"]["quotes"][0]["translated_zh"] = ""
        r7 = run_report_publish_self_checks_v12(b7, base_ctx)
        self.assertFalse(r7["passed"])
        self.assertIn("R7_QUOTE_META_AND_ZH", r7["failed_codes"])

        # R8: Leaked internal template code or plaintext order_id
        b8 = _clean_body()
        b8["sections"]["口径与局限声明"]["disclaimers"].append("版本 tpl6-v1.0 订单 ord_ws01_123456")
        r8 = run_report_publish_self_checks_v12(b8, base_ctx)
        self.assertFalse(r8["passed"])
        self.assertIn("R8_ZERO_PII_AND_INTERNAL_CODES", r8["failed_codes"])

        # Extra programmatic HARD_BLOCK guards (Stage 1+2 rework):
        # 1) Unnamed generic `核心指标` in Section 2
        b_anon = _clean_body()
        b_anon["sections"]["关键发现与数据口径"]["findings"][0]["title_cn"] = "核心指标"
        b_anon["sections"]["关键发现与数据口径"]["findings"][0]["metric_label"] = "核心指标"
        r_anon = run_report_publish_self_checks_v12(b_anon, base_ctx)
        self.assertFalse(r_anon["passed"])
        self.assertIn("R3_FIVE_TUPLE_COMPLETE", r_anon["failed_codes"])

        # 2) Raw English metadata keys (`caliber` / `benchmark_stat` / `median`) in Section 4
        b_rawk = _clean_body()
        b_rawk["sections"]["竞品与市场对照"]["caliber"] = "公开评论同口径"
        b_rawk["sections"]["竞品与市场对照"]["benchmark_stat"] = "median"
        r_rawk = run_report_publish_self_checks_v12(b_rawk, base_ctx)
        self.assertFalse(r_rawk["passed"])
        self.assertIn("R4_COMPETITOR_MEDIAN_PUBLIC", r_rawk["failed_codes"])

        # 3) Section 3 vs Section 2 denominator drift
        b_drift = _clean_body()
        b_drift["sections"]["重点主题与原话"]["themes_by_severity_rate"][0]["denominator"] = 890
        r_drift = run_report_publish_self_checks_v12(b_drift, base_ctx)
        self.assertFalse(r_drift["passed"])
        self.assertIn("R2_CROSS_SECTION_CLOSURE", r_drift["failed_codes"])

        # 4) Fake `【中文要点】` translation template blocked by R7 & R8
        b_fakezh = _clean_body()
        b_fakezh["sections"]["重点主题与原话"]["quotes"][0]["translated_zh"] = "【中文要点】公开评论：围绕「核心功能」"
        r_fakezh = run_report_publish_self_checks_v12(b_fakezh, base_ctx)
        self.assertFalse(r_fakezh["passed"])
        self.assertIn("R7_QUOTE_META_AND_ZH", r_fakezh["failed_codes"])

        # 5) Raw `Tier S` English label in Section 5 blocked by R8
        b_tiers = _clean_body()
        b_tiers["sections"]["建议动作包"]["actions"][0]["title"] = "立项评估：新结构（Tier S）"
        r_tiers = run_report_publish_self_checks_v12(b_tiers, base_ctx)
        self.assertFalse(r_tiers["passed"])
        self.assertIn("R8_ZERO_PII_AND_INTERNAL_CODES", r_tiers["failed_codes"])

        # End-to-end generate_and_publish_report HARD_BLOCK rejects publication and refunds credits (0 net charged)
        with self.assertRaises(PublishGateError) as ctx:
            generate_and_publish_report(
                self.db,
                tenant_id="tenant_ws",
                workspace_id="ws_main",
                template_code=3,
                tier="标准",
                payload={
                    "summary": "包含泄露内部版本 tpl3-v1.0 的非法报告 12.5%",
                    "findings": [
                        {
                            "five_tuple": {
                                "metric_name": "calibrated_nps",
                                "value": -26.3,
                                "numerator": 10,
                                "denominator": 38,
                                "ci_low": -45.0,
                                "ci_high": -5.0,
                                "time_window": "全部时间",
                                "caliber": "public_review",
                            }
                        }
                    ],
                    "themes_by_volume": [],
                    "themes_by_severity_rate": [],
                    "quotes": [],
                    "competitor_benchmark": {"对标口径": "公开评论同口径 · 竞品中位"},
                    "actions": [{"title": "测试动作", "priority": "P1"}],
                    "strict_v12_checks": True,
                },
            )
        self.assertIn("R8_ZERO_PII_AND_INTERNAL_CODES", str(ctx.exception))
        self.assertEqual(
            self.db.fetch_one("SELECT COUNT(*) AS c FROM reports WHERE publish_status = 'published'")["c"], 0
        )
        net_credits = self.db.fetch_one("SELECT COALESCE(SUM(credits_charged), 0) AS s FROM cost_ledger")["s"]
        self.assertEqual(net_credits, 0)

    # 9. Production environment forces real_only regardless of debug_preview query param
    def test_production_env_forces_real_only_ignoring_debug_preview(self) -> None:
        with patch.dict(os.environ, {"VOC_ENV": "production"}):
            st, ov = self._get("/api/v1/workbench/overview", {"debug_preview": "calibrated"})
            self.assertEqual(st, 200)
            self.assertEqual(ov["data_lineage"]["active_mode"], "real_only")
            self.assertFalse(ov["data_lineage"]["debug_preview_active"])

    # 10. PII sign-off & standalone signature redaction with zero review false positives
    def test_pii_signature_redaction_and_zero_review_false_positives(self) -> None:
        from backend.core.pii import assert_zero_pii, redact_pii

        samples = [
            "Please see photos attached\nAlex",
            "I want it replaced .\nAlex",
            "Thanks,\nTaylor Reed",
            "Name: Jordan Vance\n123 Oak Street, Toronto",
            "Hi, my name is Morgan Lane and my order #ZX994422 broke.",
        ]
        for raw in samples:
            redacted, cnt = redact_pii(raw)
            self.assertGreater(cnt, 0, f"Expected PII redaction on: {raw!r}")
            assert_zero_pii(redacted)
            for leaked in ("Alex", "Taylor", "Reed", "Jordan", "Vance", "Morgan", "Lane", "ZX994422"):
                self.assertNotIn(leaked, redacted, f"Leaked {leaked!r} in {redacted!r}")

        # Normal product reviews must NEVER trigger false-positive [姓名] redaction
        clean_reviews = [
            "Best investment for new parents! Worth every penny.",
            "Love this bottle washer, saves so much time every night.",
            "Thank you for designing such a quiet sterilizer and dryer.",
        ]
        for rev in clean_reviews:
            out, _ = redact_pii(rev)
            self.assertNotIn("[姓名]", out, f"False positive [姓名] on: {rev!r} -> {out!r}")

    # 11. Text gluing normalization (ALLCAPS+Cap, lower+Upper, bullet, paren, # divider)
    def test_text_gluing_normalization_cases(self) -> None:
        cases = [
            ("AVOIDING PLASTICIt's great", "AVOIDING PLASTIC It's great"),
            ("IMPECCABLEPropre et efficace", "IMPECCABLE Propre et efficace"),
            ("Main concerns:•Leaking", "Main concerns: • Leaking"),
            ("equipmentOnce installed", "equipment Once installed"),
            ("occursUntil reset", "occurs Until reset"),
            ("puéricultureAvec séchage", "puériculture Avec séchage"),
            ("good(worked)Now broken", "good(worked) Now broken"),
            ("Cracking warranty # Good evening", "Cracking warranty Good evening"),
            ("WarmSprout Pro works with iPhone", "WarmSprout Pro works with iPhone"),
        ]
        for raw, expected in cases:
            self.assertEqual(normalize_voice_text(raw), expected)

    # 12. Query 1-star conflict guard + P0 pinning before top-10 slicing + seller_feedback domain
    def test_query_one_star_conflict_guard_and_p0_pinning(self) -> None:
        with self.db.transaction():
            # Insert a 1-star voice mistakenly labeled positive, plus a low-count P0 safety voice
            self.db.execute(
                "INSERT INTO voices (voice_id, tenant_id, workspace_id, product_id, platform, site, source_domain, source_lang, country_code, rating, content_redacted, translated_zh, occurred_at, pii_redacted_at, dedup_hash) "
                "VALUES ('v_1s_err', 'tenant_ws', 'ws_main', 'prod_ws_01', 'amazon', 'amazon.com', 'review', 'en', 'US', 1, 'Broken on day one!', '第一天就坏了！', '2026-12-10T10:00:00Z', '2026-12-10T10:00:00Z', 'dh_1s_err')"
            )
            self.db.execute(
                "INSERT INTO label_results (label_id, tenant_id, workspace_id, voice_id, theme_id, sentiment, confidence, label_method, is_countable) "
                "VALUES ('lbl_1s_err', 'tenant_ws', 'ws_main', 'v_1s_err', 'THM-PQ-05', 'positive', 0.9, 'model', 1)"
            )
            # Also verify seller_feedback domain inserts cleanly after migration 0013 and survives re-applying migrations
            self.db.execute(
                "INSERT INTO voices (voice_id, tenant_id, workspace_id, product_id, platform, site, source_domain, source_lang, country_code, rating, content_redacted, translated_zh, occurred_at, pii_redacted_at, dedup_hash) "
                "VALUES ('v_sf_01', 'tenant_ws', 'ws_main', 'prod_ws_01', 'amazon', 'amazon.com', 'seller_feedback', 'en', 'US', 5, 'Fast delivery and well packed.', '配送很快且包装完好。', '2026-12-10T10:00:00Z', '2026-12-10T10:00:00Z', 'dh_sf_01')"
            )
        self.db.apply_migrations()

        st, qres = self._post(
            "/api/v1/workbench/query",
            {"query": "1星公开差评", "product_scope": "own", "source_domain": "review", "rating": 1},
        )
        self.assertEqual(st, 200)
        agg = qres["aggregations"]
        # 1-star reviews must NEVER report positive sentiment!
        self.assertEqual(agg["sentiment_counts"]["positive"], 0)
        # All matched P0 safety themes must appear explicitly in theme_distribution (never folded into __others__)
        p0_bars = [b for b in agg["theme_distribution"] if b.get("is_safety")]
        self.assertEqual(sum(b["count"] for b in p0_bars), agg["p0_count"])


if __name__ == "__main__":
    unittest.main()
