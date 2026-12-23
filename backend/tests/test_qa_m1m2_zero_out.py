"""Regression test suite locking all M1+M2 independent QA audit zero-out fixes.

Covers strictly with synthetic WarmSprout data (zero real client/competitor brands or PII):
- P0-01: 5-rule translation QC (validate_translation_zh), precision dishwasher exclusion,
         placeholder-stripped language detection (strip_redaction_placeholders)
- P0-02: Hardened PII redaction (markdown-wrapped emails, curly apostrophe / bold / EU flat /
         job-title signatures, tracking numbers 1Z/YT/TBA/36RAY, order metadata blocks, phones)
         with zero false positives on normal product reviews
- P0-03: API-level internal code leak gate across all seller-facing endpoints
- P0-06/P1-10: Hardened report R5/R6/R7 self-check blocking gates
- P1-02: Three-state polarity machine (pos > neg & neg_conc > 25% -> polarized, never weakness)
- P1-04: Deduplicated unique-voice baseline in action_handoff_snapshots
- P1-05: Unified +7/+21/+30d retest schedule across P0/P1/P2
- P1-06: Paginated GET /api/v1/workbench/findings/quotes + full lang/domain facets
- P1-09: Lightweight GET /api/v1/workbench/filters endpoint
- P1-12: SQLite-persisted L1-L4 expert auth + server-side L1 403 block & L2 quote stripping
- P1-13: Neutral tie-breaker on health_rank & rating_rank (no is_own bias)
"""

from __future__ import annotations

import json
import re
import unittest
from datetime import datetime, timezone

from backend.analytics.effect_review import build_n9_retest_schedule
from backend.analytics.workspace_views import build_products_view
from backend.api.server import VocApiRouter
from backend.core.db import Database
from backend.core.ingest_gate import apply_ingest_gate_to_voice
from backend.core.pii import assert_zero_pii, redact_pii
from backend.core.sso import SessionTokenStore
from backend.core.text_clean import (
    detect_language_code,
    normalize_voice_text,
    strip_redaction_placeholders,
    validate_translation_zh,
)
from backend.core.voc_config import classify_theme_polarity
from backend.reports.engine import run_report_publish_self_checks_v12
from backend.run_server import build_static_tokens, seed_demo_database


class TestPiiAndTextCleanHardening(unittest.TestCase):
    def test_markdown_wrapped_email_and_tracking_and_order_blocks_redacted(self) -> None:
        raw = (
            "Conversation with Sample Customer\n"
            "Please contact _alice.sample@example.com_ or *bob_test@sample.org*.\n"
            "Tracking: 1Z999AA10123456784 and YT24321000012345 and 36RAY99887766.\n"
            "Order Total: $189.99\n"
            "Order Status: Shipped\n"
            "ASIN: B0WS000001\n"
            "Phone: 555-234-5678\n"
            "Regards,\n"
            "**Jordan Vance**\n"
            "Flat 12, Oak Court, London SW1A 1AA"
        )
        cleaned, count = redact_pii(normalize_voice_text(raw))
        self.assertGreater(count, 0)
        self.assertNotIn("alice.sample@example.com", cleaned)
        self.assertNotIn("bob_test@sample.org", cleaned)
        self.assertNotIn("1Z999AA10123456784", cleaned)
        self.assertNotIn("YT24321000012345", cleaned)
        self.assertNotIn("36RAY99887766", cleaned)
        self.assertNotIn("555-234-5678", cleaned)
        self.assertNotIn("Jordan Vance", cleaned)
        self.assertNotIn("SW1A 1AA", cleaned)
        self.assertNotIn("Conversation with", cleaned)
        self.assertTrue(assert_zero_pii(cleaned))

    def test_curly_apostrophe_signature_and_attachment_stripped(self) -> None:
        raw = (
            "The bottle warmer lid keeps dripping after washing.\n"
            "Attached: IMG_2026_12_10 (1).jpg and receipt copy.pdf\n"
            "Thank you,\n"
            "Claire O’Connor"
        )
        cleaned, _ = redact_pii(normalize_voice_text(raw))
        self.assertNotIn("IMG_2026_12_10", cleaned)
        self.assertNotIn("receipt copy.pdf", cleaned)
        self.assertNotIn("Claire O’Connor", cleaned)
        self.assertIn("bottle warmer lid keeps dripping", cleaned)

    def test_normal_multilingual_reviews_have_zero_false_positives(self) -> None:
        review = (
            "WarmSprout Pro heats 180ml milk to 37C in 4 minutes! "
            "Great for 3am night feeds; saved us 20% time compared with our old warmer."
        )
        cleaned, count = redact_pii(normalize_voice_text(review))
        self.assertEqual(count, 0)
        self.assertEqual(cleaned, review)
        self.assertTrue(assert_zero_pii(cleaned))

    def test_placeholder_stripped_language_detection_and_translation_qc(self) -> None:
        ticket_en = "Hello [姓名], my order [订单号] warmer stopped heating after two weeks [编号已脱敏]."
        self.assertEqual(detect_language_code(ticket_en)[0], "en")
        self.assertNotIn("姓名", strip_redaction_placeholders(ticket_en))

        # Rule 1: zh == raw fails
        self.assertFalse(validate_translation_zh(ticket_en, ticket_en)[0])
        # Rule 2: literal \n fails
        self.assertFalse(validate_translation_zh("Good warmer.", "很好的温奶器\\n非常方便")[0])
        # Rule 3: pseudo-truncation fails
        self.assertFalse(validate_translation_zh("Very long English review " * 15, "简短摘要...")[0])
        # Rule 5: bottle washer mistranslated as 洗碗机 fails
        self.assertFalse(
            validate_translation_zh(
                "This bottle washer cleans six bottles quickly and sterilizes them well.",
                "这款洗碗机能快速清洗六个奶瓶并很好地消毒。",
                check_bottle_washer_terms=True,
            )[0]
        )
        # Precision guard: genuine dishwasher review translated as 洗碗机 MUST PASS!
        self.assertTrue(
            validate_translation_zh(
                "Much faster than running our full dishwasher twice a day for baby bottles.",
                "比每天为宝宝奶瓶开两次大型洗碗机快多了。",
                check_bottle_washer_terms=True,
            )[0]
        )
        self.assertTrue(
            validate_translation_zh(
                "Le lave vaisselle prend trop de temps pour les biberons.",
                "用洗碗机洗奶瓶实在太费时间了。",
                check_bottle_washer_terms=True,
            )[0]
        )


class TestPolarityRetestAndNeutralTieBreak(unittest.TestCase):
    def test_polarity_three_state_never_marks_pos_gt_neg_as_weakness(self) -> None:
        # pos=120, neg=80 -> neg/(pos+neg)=40% > 25%, pos > neg -> MUST be polarized, NEVER weakness
        res = classify_theme_polarity(120, 80, 0)
        self.assertEqual(res["state"], "polarized")
        self.assertEqual(res["label_cn"], "两极分化")

        # Pure advantage: pos > neg, neg/(pos+neg) <= 25%, pos >= 5
        res_pure = classify_theme_polarity(80, 20, 0)
        self.assertEqual(res_pure["state"], "pure_advantage")

        # Weakness: strictly neg >= pos and neg > 0
        res_weak = classify_theme_polarity(10, 30, 0)
        self.assertEqual(res_weak["state"], "weakness")

    def test_unified_retest_schedule_prd_v12(self) -> None:
        dt = datetime(2026, 4, 1, tzinfo=timezone.utc)
        for sev in ("P0", "P1", "P2"):
            sched = build_n9_retest_schedule(sev, dt)
            self.assertEqual(sched["label"], "+7/+21/+30d")
            self.assertEqual(sched["offsets_days"], [7, 21, 30])

    def test_neutral_ranking_tie_breaker_has_no_own_product_bias(self) -> None:
        # Both own and competitor have identical health_score=69.0 (capped by P0) or identical avg_rating=4.5,
        # but competitor has higher rating / NPS -> competitor MUST rank ahead of own product!
        products = [
            {
                "product_id": "p_own",
                "title": "WarmSprout Z-Model",
                "is_own_product": 1,
                "slot_index": 0,
                "platform": "amazon",
                "site": "amazon.com",
                "country_code": "US",
                "external_sku_or_asin": "B0OWN00001",
                "category": "feeding",
            },
            {
                "product_id": "p_cmp",
                "title": "Alpha Comp",
                "is_own_product": 0,
                "slot_index": 1,
                "platform": "amazon",
                "site": "amazon.com",
                "country_code": "US",
                "external_sku_or_asin": "B0CMP00001",
                "category": "feeding",
            },
        ]
        themes = [{"theme_id": "THM-PQ-01", "name_cn": "电气与过热安全隐患", "risk_level": "P0", "dept_owner": "安全"}]
        voices = []
        labels = []
        # Own: 20 reviews (15x 5★, 4x 4★, 1x 1★ safety) -> high raw score capped to 69.0 by P0
        # Comp: 20 reviews (18x 5★, 1x 4★, 1x 1★ safety) -> higher rating/NPS, also capped to 69.0 by P0
        for idx in range(20):
            r_own = 1 if idx == 0 else (5 if idx <= 15 else 4)
            r_cmp = 1 if idx == 0 else (5 if idx <= 18 else 4)
            voices.append({
                "voice_id": f"vo_{idx}", "product_id": "p_own", "source_domain": "review",
                "rating": r_own, "source_lang": "en", "country_code": "US", "occurred_at": "2026-12-01",
                "content_redacted": "ok", "translated_zh": "正常", "is_vine": 0,
            })
            voices.append({
                "voice_id": f"vc_{idx}", "product_id": "p_cmp", "source_domain": "review",
                "rating": r_cmp, "source_lang": "en", "country_code": "US", "occurred_at": "2026-12-01",
                "content_redacted": "ok", "translated_zh": "正常", "is_vine": 0,
            })
            if idx == 0:
                labels.append({"voice_id": "vo_0", "theme_id": "THM-PQ-01", "sentiment": "negative", "is_countable": 1, "label_method": "llm"})
                labels.append({"voice_id": "vc_0", "theme_id": "THM-PQ-01", "sentiment": "negative", "is_countable": 1, "label_method": "llm"})
            else:
                labels.append({"voice_id": f"vo_{idx}", "theme_id": "THM-UD-01", "sentiment": "positive", "is_countable": 1, "label_method": "llm"})
                labels.append({"voice_id": f"vc_{idx}", "theme_id": "THM-UD-01", "sentiment": "positive", "is_countable": 1, "label_method": "llm"})
        view = build_products_view(products, voices, labels, themes, [])
        own_s = view["own_products"][0]
        cmp_s = view["competitor_products"][0]
        self.assertEqual(own_s["health_score"], 69.0)
        self.assertEqual(cmp_s["health_score"], 69.0)
        self.assertEqual(cmp_s["health_rank"], 1)
        self.assertEqual(own_s["health_rank"], 2)
        self.assertEqual(cmp_s["rating_rank"], 1)
        self.assertEqual(own_s["rating_rank"], 2)


class TestApiContractsAndGates(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        self.db.apply_migrations()
        info = seed_demo_database(self.db)
        self.tenant_id = str(info["tenant_id"])
        self.workspace_id = str(info["workspace_id"])
        tokens = build_static_tokens({}, tenant_id=self.tenant_id, workspace_id=self.workspace_id, user_id="user_owner")
        self.router = VocApiRouter(self.db, SessionTokenStore(self.db, tokens), default_workspace_id=self.workspace_id)
        self.headers = {"Authorization": "Bearer sage_internal_dev_token"}

    def test_api_display_fields_have_zero_internal_code_leaks(self) -> None:
        forbidden_re = re.compile(
            r"(\(D(?:0[1-9]|[12]\d|3[0-4])\)|（D(?:0[1-9]|[12]\d|3[0-4])）|【待确认】|B6（T2）|slot 0|MONITORED_PRODUCTS|D01_OWN_BS03)"
        )
        display_keys = {"label_cn", "note_cn", "name_cn", "title", "summary", "summary_cn", "headline", "detail", "note", "source_note"}

        def walk(obj: object, path: str, leaks: list) -> None:
            if isinstance(obj, dict):
                for k, v in obj.items():
                    if k in display_keys and isinstance(v, str):
                        if forbidden_re.search(v):
                            leaks.append((f"{path}.{k}", v))
                    else:
                        walk(v, f"{path}.{k}", leaks)
            elif isinstance(obj, list):
                for i, item in enumerate(obj):
                    walk(item, f"{path}[{i}]", leaks)

        leaks: list = []
        for ep in (
            "/api/v1/workbench/overview",
            "/api/v1/workbench/products",
            "/api/v1/workbench/connections",
            "/api/v1/workbench/onboarding",
            "/api/v1/workbench/filters",
            "/api/v1/workbench/reports/templates",
        ):
            st, body = self.router.handle_request("GET", ep, headers=self.headers)
            self.assertEqual(st, 200, ep)
            walk(body, ep, leaks)
        self.assertEqual(leaks, [], f"Internal code leak in API display fields: {leaks}")

    def test_expert_auth_persistence_and_server_enforcement(self) -> None:
        st, initial = self.router.handle_request("GET", "/api/v1/workbench/expert-auth", headers=self.headers)
        self.assertEqual(st, 200)
        self.assertTrue(initial["l1_summary"])
        self.assertTrue(initial["l2_quotes_metrics"])

        # Turn off L1 -> persisted in SQLite & blocks handoff with 403
        st_put, saved = self.router.handle_request(
            "PUT",
            "/api/v1/workbench/expert-auth",
            headers=self.headers,
            body={"l1_summary": False, "l2_quotes_metrics": True, "l3_product_matrix": True, "l4_auto_effect_sync": True},
        )
        self.assertEqual(st_put, 200)
        self.assertFalse(saved["l1_summary"])

        st_get2, reloaded = self.router.handle_request("GET", "/api/v1/workbench/expert-auth", headers=self.headers)
        self.assertEqual(st_get2, 200)
        self.assertFalse(reloaded["l1_summary"])

        st_ho_block, ho_block = self.router.handle_request(
            "POST",
            "/api/v1/workbench/actions/handoff",
            headers=self.headers,
            body={"product_id": "prod_ws_01", "theme_id": "THM-PQ-01", "title": "安全排查", "severity": "P0"},
        )
        self.assertEqual(st_ho_block, 403)
        self.assertEqual(ho_block.get("error"), "expert_auth_l1_disabled")

        # Turn on L1, turn off L2 -> handoff succeeds but selected_quote_ids stripped server-side
        self.router.handle_request(
            "PUT",
            "/api/v1/workbench/expert-auth",
            headers=self.headers,
            body={"l1_summary": True, "l2_quotes_metrics": False, "l3_product_matrix": True, "l4_auto_effect_sync": True},
        )
        st_ho_ok, ho_ok = self.router.handle_request(
            "POST",
            "/api/v1/workbench/actions/handoff",
            headers=self.headers,
            body={
                "product_id": "prod_ws_01",
                "theme_id": "THM-PQ-01",
                "title": "安全排查 L2 关闭测试",
                "severity": "P0",
                "selected_quote_ids": ["v_p0_01", "v_syn_001"],
            },
        )
        self.assertIn(st_ho_ok, (200, 201), ho_ok)
        snap = ho_ok.get("baseline_snapshot") or {}
        self.assertEqual(snap.get("quote_ids"), [])

    def test_handoff_baseline_uses_deduplicated_voice_denominator(self) -> None:
        # Insert an extra theme label on an ALREADY labeled own voice so len(labels) > unique_labeled_voices
        own_voice = self.db.fetch_one(
            """
            SELECT vl.voice_id
            FROM label_results vl
            JOIN voices v ON v.voice_id = vl.voice_id
            WHERE vl.tenant_id = ? AND v.product_id = 'prod_ws_01' AND vl.is_countable = 1
            LIMIT 1
            """,
            (self.tenant_id,),
        )
        self.assertIsNotNone(own_voice)
        with self.db.transaction():
            self.db.execute(
                """
                INSERT INTO label_results (
                    label_id, tenant_id, workspace_id, voice_id, theme_id,
                    sentiment, confidence, label_method, is_countable
                ) VALUES ('lb_dup_denom_test', ?, ?, ?, 'THM-VP-01', 'negative', 0.9, 'model', 1)
                """,
                (self.tenant_id, self.workspace_id, own_voice["voice_id"]),
            )
        cnt_unique = self.db.fetch_one(
            """
            SELECT COUNT(DISTINCT vl.voice_id) AS c
            FROM label_results vl
            JOIN voices v ON v.voice_id = vl.voice_id
            WHERE vl.tenant_id = ? AND v.product_id = 'prod_ws_01' AND vl.is_countable = 1
            """,
            (self.tenant_id,),
        )["c"]
        cnt_rows = self.db.fetch_one(
            """
            SELECT COUNT(*) AS c
            FROM label_results vl
            JOIN voices v ON v.voice_id = vl.voice_id
            WHERE vl.tenant_id = ? AND v.product_id = 'prod_ws_01' AND vl.is_countable = 1
            """,
            (self.tenant_id,),
        )["c"]
        self.assertGreater(cnt_rows, cnt_unique)

        st, res = self.router.handle_request(
            "POST",
            "/api/v1/workbench/actions/handoff",
            headers=self.headers,
            body={"product_id": "prod_ws_01", "theme_id": "THM-PQ-01", "title": "去重分母验证", "severity": "P0"},
        )
        self.assertIn(st, (200, 201), res)
        cnt_pub_unique = self.db.fetch_one(
            """
            SELECT COUNT(DISTINCT vl.voice_id) AS c
            FROM label_results vl
            JOIN voices v ON v.voice_id = vl.voice_id
            WHERE vl.tenant_id = ? AND v.product_id = 'prod_ws_01' AND v.source_domain = 'review' AND vl.is_countable = 1
            """,
            (self.tenant_id,),
        )["c"]
        # Stage 1-6: primary baseline uses public-review deduplicated voices; all-channel deduplicated is stored alongside
        self.assertEqual(res["baseline_snapshot"]["baseline_samples"], cnt_pub_unique)
        self.assertEqual(res["baseline_snapshot"]["baseline_public_samples"], cnt_pub_unique)
        self.assertEqual(res["baseline_snapshot"]["baseline_all_channel_samples"], cnt_unique)

    def test_paginated_finding_quotes_and_lightweight_filters(self) -> None:
        st_f, flt = self.router.handle_request("GET", "/api/v1/workbench/filters", headers=self.headers)
        self.assertEqual(st_f, 200)
        self.assertIn("available_filters", flt)
        self.assertGreater(len(flt["available_filters"]["countries"]), 0)
        self.assertLess(len(json.dumps(flt)), 12000)

        st_q, qpage = self.router.handle_request(
            "GET",
            "/api/v1/workbench/findings/quotes",
            headers=self.headers,
            query_params={"product_id": "prod_ws_01", "theme_id": "THM-PQ-01", "sentiment": "negative", "page": "1", "page_size": "5"},
        )
        self.assertEqual(st_q, 200)
        self.assertIn("available_langs", qpage)
        self.assertIn("available_domains", qpage)
        self.assertGreaterEqual(qpage["total_count"], 1)

    def test_hardened_report_self_check_blocks_r5_r6_r7_violations(self) -> None:
        bad_body = {
            "sections": {
                "结论摘要": {"summary": "简短空壳模板。"},
                "关键发现与数据口径": {"findings": [{"title_cn": "测试发现"}]},
                "重点主题与原话": {
                    "themes_by_volume": [{"theme_id": "THM-PQ-01", "name_cn": "电气与过热安全隐患", "is_safety": True, "negative_count": 3, "denominator": 40}],
                    "themes_by_severity_rate": [{"theme_id": "THM-PQ-01", "name_cn": "电气与过热安全隐患", "is_safety": True, "negative_count": 3, "denominator": 40}],
                    "quotes": [
                        {
                            "voice_id": "v1",
                            "product_title": "WarmSprout Pro",
                            "content_redacted": "This bottle warmer overheated badly during charging.",
                            "translated_zh": "This bottle warmer overheated badly during charging.",
                        }
                    ],
                },
                "竞品与市场对照": {"本品样本数": 40, "有效对标竞品数": 3},
                "建议动作包": {"actions": [{"title": "常规优化", "priority": "P2", "handoff_target": "品控与产品改良专家"}]},
                "口径与局限声明": {"disclaimers": []},
            }
        }
        sc = run_report_publish_self_checks_v12(
            bad_body,
            {
                "strict_v12_checks": True,
                "expected_denom": 40,
                "tier_comp_limit": 3,
                "has_active_p0_safety": True,
            },
        )
        failed = {c["id"] for c in sc["checks"] if not c["passed"]}
        self.assertIn("R5_NON_EMPTY_QUANT_SUMMARY", failed)
        self.assertIn("R6_NON_EMPTY_ACTION_PACK", failed)
        self.assertIn("R7_QUOTE_META_AND_ZH", failed)
        self.assertEqual(sc["status"], "HARD_BLOCK")

    def test_g17_hardened_pii_text_clean_and_translation_gates(self) -> None:
        # P0-03: Quoted Zendesk follow-up boilerplate + JobTitle, Company, Inc. signature line
        raw_ticket = (
            'This is a follow-up to your previous request #88412 "Conversation with Alice"\n'
            "Hello, the lower rack arrived damaged during transit.\n"
            "Jane Doe\n"
            "Designer, Acme Construction Management, Inc.\n"
            "555-312-9012"
        )
        raw_zh = (
            '这是针对您之前 [工单号] “与 [姓名] 的对话 ...” 的后续跟进\n'
            "您好，下层篮架在运输过程中损坏了。\n"
            "设计师，Acme Construction Management, Inc."
        )
        gated = apply_ingest_gate_to_voice(content=raw_ticket, translated_zh=raw_zh, country_code="US")
        self.assertNotIn("Conversation with", gated["content_redacted"])
        self.assertNotIn("follow-up to your previous", gated["content_redacted"])
        self.assertNotIn("Acme Construction", gated["content_redacted"])
        self.assertNotIn("Acme Construction", gated["translated_zh"])
        self.assertNotIn("后续跟进", gated["translated_zh"])
        assert_zero_pii(gated["content_redacted"])
        assert_zero_pii(gated["translated_zh"])

        # P1-05 & P2-13: Single unicode ellipsis truncation, 0.18 ratio on >=400 chars, foreign residual, tablets->药片
        long_en = "This baby bottle washer works very well for daily pumping schedules. " * 9
        ok_ellip, r_ellip = validate_translation_zh(long_en, "这款奶瓶清洗机对日常吸奶安排非常有帮助，省下了很多时间，清洗干净且烘干彻底，每天运行多次都很稳定，我们…")
        self.assertFalse(ok_ellip)
        self.assertIn("pseudo_truncated", r_ellip)
        self.assertIn("suspiciously_short_summary", r_ellip)

        ok_for, r_for = validate_translation_zh("I literally use this every day!", "我 literalmente 每天都在用！")
        self.assertFalse(ok_for)
        self.assertIn("foreign_residual", r_for)

        ok_de_mix, r_de_mix = validate_translation_zh(
            "Eine wahre Erleichterung.",
            "Eine wahre Erleichterung. (德语原评：真是一种解脱。)",
        )
        self.assertFalse(ok_de_mix)
        self.assertIn("foreign_residual", r_de_mix)

        ok_tab, r_tab = validate_translation_zh(
            "I only use the brand detergent tablets for washing bottles.",
            "我只使用原厂品牌的药片来清洗奶瓶。",
            check_bottle_washer_terms=True,
        )
        self.assertFalse(ok_tab)
        self.assertIn("detergent_tablet_mistranslation", r_tab)

    def test_g17_reports_hard_block_empty_placeholder_and_deep_module_schema(self) -> None:
        # P0-01 & P1-01: R3 blocks 0/1 fake five-tuples and missing deep-module fields; R5 blocks "暂无结论"
        bad_body = {
            "sections": {
                "结论摘要": {"summary": "卖点矩阵与 Listing 优化包所需数据源尚未接入，本期暂无结论。"},
                "关键发现与数据口径": {
                    "findings": [
                        {
                            "title_cn": "详情页卖点过度承诺占比",
                            "five_tuple": {
                                "metric_name": "over_promise_ratio",
                                "numerator": 0.0,
                                "denominator": 1.0,
                                "caliber": "country_selling_point_matrix",
                            },
                        }
                    ]
                },
                "重点主题与原话": {
                    "themes_by_volume": [],
                    "themes_by_severity_rate": [],
                    "quotes": [],
                    "template_deep_module": {
                        "brand_association_keywords": [{"keyword_cn": "", "total_mentions": None}],
                        "controversy_topics": [{"theme_name": "undefined", "negative": 1, "positive": 0}],
                    },
                },
                "竞品与市场对照": {"本品样本数": 40},
                "建议动作包": {"actions": []},
                "口径与局限声明": {"disclaimers": []},
            }
        }
        sc = run_report_publish_self_checks_v12(bad_body, {"strict_v12_checks": True})
        failed = {c["id"] for c in sc["checks"] if not c["passed"]}
        self.assertIn("R3_FIVE_TUPLE_COMPLETE", failed)
        self.assertIn("R5_NON_EMPTY_QUANT_SUMMARY", failed)
        self.assertEqual(sc["status"], "HARD_BLOCK")

    def test_g17_reports_3_5_7_consistent_ci_and_zero_pending_pricing_tag(self) -> None:
        # P2-12: billing pricing_note has zero 【待确认】 / T1 leak
        st_b, billing = self.router.handle_request("GET", "/api/v1/workbench/billing", headers=self.headers)
        self.assertEqual(st_b, 200)
        self.assertNotIn("【待确认", billing["pricing_note"])
        self.assertNotIn("T1", billing["pricing_note"])

        # P1-02: Report #3 Section 2 detractor Wilson CI matches Section 3 Wilson CI identically
        st3, r3 = self.router.handle_request(
            "POST", "/api/v1/workbench/reports/generate", headers=self.headers, body={"template_code": 3, "tier": "标准"}
        )
        self.assertEqual(st3, 200, r3)
        secs3 = r3["body"]["sections"]
        det_f = next(
            f for f in secs3["关键发现与数据口径"]["findings"]
            if (f.get("five_tuple") or {}).get("metric_name") == "top_nps_detractor_rate"
        )
        det_ft = det_f["five_tuple"]
        s3_match = next(
            t for t in secs3["重点主题与原话"]["themes_by_volume"]
            if int(t["negative_count"]) == int(det_ft["numerator"])
        )
        self.assertAlmostEqual(float(det_ft["ci_low"]), float(s3_match["ci_low"]), places=3)
        self.assertAlmostEqual(float(det_ft["ci_high"]), float(s3_match["ci_high"]), places=3)

        # P1-01: Report #5 & #7 publish real non-empty findings (zero 0/1, zero "暂无结论")
        for tc in (5, 7):
            st_x, rx = self.router.handle_request(
                "POST", "/api/v1/workbench/reports/generate", headers=self.headers, body={"template_code": tc, "tier": "标准"}
            )
            self.assertEqual(st_x, 200, (tc, rx))
            sx = rx["body"]["sections"]
            self.assertNotIn("暂无结论", sx["结论摘要"]["summary"])
            for f in sx["关键发现与数据口径"]["findings"]:
                ft = f.get("five_tuple") or {}
                self.assertFalse(float(ft.get("denominator", 1)) <= 1.0 and float(ft.get("numerator", 0)) == 0.0)


if __name__ == "__main__":
    unittest.main()
