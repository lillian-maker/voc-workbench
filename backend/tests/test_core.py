"""Comprehensive unittest suite for VOC backend core (CR-01..CR-14, PII, Publish Gates, RBAC)."""

from __future__ import annotations

import json
import sqlite3
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Ensure voc-workbench root is importable regardless of cwd
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from backend.core.auth_rbac import (
    ForbiddenError,
    UnauthorizedError,
    authenticate_request,
    serialize_for_expert,
    verify_expert_grant,
)
from backend.core.db import Database, TenantIsolationError
from backend.core.pii import (
    PIILeakError,
    assert_zero_pii,
    redact_pii,
    strip_blacklisted_fields,
)
from backend.core.publish_gates import (
    PublishGateError,
    assert_cross_page_consistency,
    atomic_publish_report,
    check_missing_build_alert,
    register_claims,
)


class TestCR01ToCR14SchemaAndIsolation(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        self.db.apply_migrations()

        # Seed two isolated tenants
        with self.db.transaction():
            self.db.execute(
                "INSERT INTO tenants (tenant_id, workspace_id, name, subscription_tier) VALUES (?, ?, ?, ?)",
                ("t_alpha", "ws_a", "Alpha Brands", "growth"),
            )
            self.db.execute(
                "INSERT INTO tenants (tenant_id, workspace_id, name, subscription_tier) VALUES (?, ?, ?, ?)",
                ("t_beta", "ws_b", "Beta Brands", "enterprise"),
            )
            self.db.execute(
                """
                INSERT INTO monitored_products (
                    product_id, tenant_id, workspace_id, slot_index, is_own_product,
                    platform, site, country_code, external_sku_or_asin, title
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                ("prod_a1", "t_alpha", "ws_a", 0, 1, "amazon", "US", "US", "B0ALPHA001", "Alpha Bottle"),
            )
            self.db.execute(
                """
                INSERT INTO monitored_products (
                    product_id, tenant_id, workspace_id, slot_index, is_own_product,
                    platform, site, country_code, external_sku_or_asin, title
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                ("prod_b1", "t_beta", "ws_b", 0, 1, "amazon", "US", "US", "B0BETA0001", "Beta Bottle"),
            )
            self.db.execute(
                """
                INSERT INTO theme_trees (
                    theme_id, tenant_id, workspace_id, layer, name_cn, name_en,
                    definition, dept_owner, risk_level, gate_status, confidence_floor
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "thm_leak",
                    "t_alpha",
                    "ws_a",
                    "core",
                    "漏水密封",
                    "Leakage & Seal",
                    "Liquid leaking from lid or gasket",
                    "product",
                    "P1",
                    "passed",
                    0.75,
                ),
            )
            self.db.execute(
                """
                INSERT INTO voices (
                    voice_id, tenant_id, workspace_id, product_id, source_domain,
                    platform, site, country_code, source_lang, locale, occurred_at,
                    rating, is_own_product, content_redacted, translated_zh, translated_en,
                    pii_redacted_at, dedup_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "v_a1",
                    "t_alpha",
                    "ws_a",
                    "prod_a1",
                    "review",
                    "amazon",
                    "US",
                    "US",
                    "en",
                    "en-US",
                    "2026-04-01T10:00:00Z",
                    2.0,
                    1,
                    "Lid leaks after two weeks.",
                    "两周后瓶盖漏水。",
                    "Lid leaks after two weeks.",
                    "2026-04-01T10:01:00Z",
                    "hash_a1",
                ),
            )
            self.db.execute(
                """
                INSERT INTO voices (
                    voice_id, tenant_id, workspace_id, product_id, source_domain,
                    platform, site, country_code, source_lang, locale, occurred_at,
                    rating, is_own_product, content_redacted, translated_zh, translated_en,
                    pii_redacted_at, dedup_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "v_b1",
                    "t_beta",
                    "ws_b",
                    "prod_b1",
                    "service_ticket",
                    "shopify",
                    "US",
                    "US",
                    "en",
                    "en-US",
                    "2026-04-01T11:00:00Z",
                    1.0,
                    1,
                    "Beta private ticket text.",
                    "Beta 私有工单内容。",
                    "Beta private ticket text.",
                    "2026-04-01T11:01:00Z",
                    "hash_b1",
                ),
            )

    def tearDown(self) -> None:
        self.db.close()

    def test_all_cr01_to_cr14_tables_created_and_idempotent(self) -> None:
        # Re-applying migration must succeed cleanly without errors
        self.db.apply_migrations()
        tables = set(self.db.list_tables())
        expected = {
            "tenants",
            "users",
            "monitored_products",
            "public_raw_cache",
            "oauth_connections",
            "voices",
            "evidences",
            "theme_trees",
            "subcluster_versions",
            "label_results",
            "metric_snapshots",
            "tracked_claims",
            "action_items",
            "ai_visibility_prompts",
            "ai_visibility_runs",
            "ai_visibility_answers",
            "expert_grants",
            "audit_logs",
            "claim_registry",
            "reports",
            "app_artifact_pointers",
            "cost_ledger",
            "query_quota_daily",
            "price_catalog",
            "scheduled_builds",
        }
        self.assertTrue(expected.issubset(tables), f"Missing tables: {expected - tables}")

        # CR-06: public_raw_cache must strictly NOT contain tenant_id
        cache_cols = set(self.db.table_columns("public_raw_cache"))
        self.assertNotIn("tenant_id", cache_cols)
        self.assertIn("expires_at", cache_cols)

        # CR-05 / E6: Default price catalog seeded with 8 report SKUs + 3 subscription tier SKUs (0 credits until T1)
        catalog = self.db.fetch_all("SELECT * FROM price_catalog")
        report_skus = [r for r in catalog if r["item_category"] == "report"]
        tier_skus = [r for r in catalog if r["item_category"] == "monitoring_tier"]
        self.assertEqual(len(report_skus), 8)
        self.assertEqual(len(tier_skus), 3)
        self.assertTrue(all(row["credits_price"] == 0 for row in catalog))

    def test_tenant_isolation_enforced(self) -> None:
        alpha_voices = self.db.tenant_select("voices", tenant_id="t_alpha", workspace_id="ws_a")
        self.assertEqual(len(alpha_voices), 1)
        self.assertEqual(alpha_voices[0]["voice_id"], "v_a1")

        # Attempting to read Beta's voice using Alpha's tenant_id returns empty
        cross = self.db.tenant_select(
            "voices",
            tenant_id="t_alpha",
            workspace_id="ws_a",
            where="voice_id = ?",
            params=("v_b1",),
        )
        self.assertEqual(cross, [])

        # Trying to tenant_select global public_raw_cache raises TenantIsolationError
        with self.assertRaises(TenantIsolationError):
            self.db.tenant_select("public_raw_cache", tenant_id="t_alpha")

    def test_rule_label_never_countable_invariant(self) -> None:
        # Valid: rule with is_countable = 0
        with self.db.transaction():
            self.db.execute(
                """
                INSERT INTO label_results (
                    label_id, tenant_id, workspace_id, voice_id, theme_id,
                    sentiment, intensity, confidence, label_method, is_countable, api_route
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                ("lbl_rule_ok", "t_alpha", "ws_a", "v_a1", "thm_leak", "negative", 3, 0.9, "rule", 0, "RULE"),
            )

        # Invalid: rule with is_countable = 1 MUST fail CHECK constraint
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db.transaction():
                self.db.execute(
                    """
                    INSERT INTO label_results (
                        label_id, tenant_id, workspace_id, voice_id, theme_id,
                        sentiment, intensity, confidence, label_method, is_countable, api_route
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    ("lbl_rule_bad", "t_alpha", "ws_a", "v_a1", "thm_leak", "negative", 3, 0.9, "rule", 1, "RULE"),
                )

        # Valid: model with is_countable = 1
        with self.db.transaction():
            self.db.execute(
                """
                INSERT INTO label_results (
                    label_id, tenant_id, workspace_id, voice_id, theme_id,
                    sentiment, intensity, confidence, label_method, is_countable, api_route
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                ("lbl_model_ok", "t_alpha", "ws_a", "v_a1", "thm_leak", "negative", 4, 0.88, "model", 1, "API1"),
            )


class TestPIIBlacklistAndRedaction(unittest.TestCase):
    def test_strip_blacklisted_fields_recursive(self) -> None:
        raw_record = {
            "voice_id": "v_001",
            "author": "Jane Doe",
            "author_name": "Jane Doe",
            "buyer_name": "Jane D.",
            "customer_name": "Jane Doe",
            "email": "jane@example.com",
            "phone": "+1-415-555-0199",
            "address": "742 Evergreen Terrace",
            "shipping_address": "742 Evergreen Terrace, Springfield, IL 62704",
            "reviewer_id": "A3XYZ999",
            "rating": 2,
            "nested": [
                {"email": "hidden@example.com", "note": "keep me"},
            ],
        }
        cleaned = strip_blacklisted_fields(raw_record)
        for key in (
            "author",
            "author_name",
            "buyer_name",
            "customer_name",
            "email",
            "phone",
            "address",
            "shipping_address",
            "reviewer_id",
        ):
            self.assertNotIn(key, cleaned)
        self.assertEqual(cleaned["voice_id"], "v_001")
        self.assertEqual(cleaned["rating"], 2)
        self.assertEqual(cleaned["nested"], [{"note": "keep me"}])
        # Original must remain unmutated
        self.assertIn("email", raw_record)

    def test_redact_pii_across_12_realistic_en_zh_fr_samples(self) -> None:
        samples = [
            # 1. EN Amazon buyer message with order ID, email, phone, sign-off
            "Dear John Smith, my order 112-3456789-1234567 arrived cracked. Email me at john.smith@gmail.com or call +1-415-555-0199. Thanks, John Smith",
            # 2. EN shipping address + signed S3 attachment URL
            "Shipped wrong color to 742 Evergreen Terrace, Apt 4B, Austin, TX 78701. Photo: https://s3.amazonaws.com/bucket/proof.jpg?X-Amz-Signature=abcdef",
            # 3. EN US phone with parentheses + Sincerely sign-off
            "Please refund immediately, call (212) 555-0147 before 5pm. Sincerely, Sarah Connor",
            # 4. EN UK international phone + dotted email
            "Hi David Miller, reach me on +44 20 7946 0958 or david.m+voc@company.co.uk regarding replacement.",
            # 5. ZH buyer message with CN mobile, email, Chinese address, contact name
            "订单 114-9876543-7654321 漏液严重，请寄补发到北京市朝阳区建国路88号3单元502室，请联系张三，电话 13812345678，邮箱 zhangsan@163.com。",
            # 6. ZH landline + Guangdong address + recipient name
            "收件人：王芳，地址广东省深圳市南山区科技园南区12栋304室，座机 0755-26668888，附破损视频 https://cdn.example.cn/video/123?token=xyz",
            # 7. ZH +86 spaced mobile + Shanghai address + contact name
            "商品包装破损，请送到上海市浦东新区张江路100号5栋，联系李明，手机 +86 139-8765-4321。",
            # 8. FR customer review/message with French phone, address, greeting & sign-off
            "Bonjour Marie Dupont, ma commande 405-1122334-5566778 n'est pas arrivée au 12 Rue de la Paix, 75002 Paris. Appelez le 06 12 34 56 78. Cordialement, Marie Dupont",
            # 9. FR international +33 phone + email + URL
            "Merci, Jean Martin. Vous pouvez voir la photo sur https://files.shop.fr/img/99?sig=123 ou écrire à jean.martin@orange.fr (+33 6 12 34 56 78).",
            # 10. EN service ticket with multiple order IDs and S3 URI
            "Replaced 111-2222222-3333333 with 111-4444444-5555555, see s3://voc-uploads/ticket-88.png. Best regards, Emily Clark",
            # 11. EN dotted US phone + Blvd address
            "Delivered to 4500 Oakwood Blvd, Suite 200 instead of my house. Call 310.555.0192.",
            # 12. ZH contact with colon + 010 landline
            "联系人：赵磊，北京市海淀区中关村大街18号2楼，电话 010-88886666。",
        ]

        for idx, sample in enumerate(samples, start=1):
            redacted, count = redact_pii(sample)
            self.assertGreater(count, 0, f"Sample {idx} should have redacted at least 1 PII item")
            self.assertTrue(
                assert_zero_pii(redacted),
                f"Sample {idx} still had PII after redaction: {redacted}",
            )

        # Verify expected placeholders appear on sample 1 & sample 5
        r1, _ = redact_pii(samples[0])
        self.assertIn("[姓名]", r1)
        self.assertIn("[订单号]", r1)
        self.assertIn("[邮箱]", r1)
        self.assertIn("[电话]", r1)

        r5, _ = redact_pii(samples[4])
        self.assertIn("[订单号]", r5)
        self.assertIn("[地址]", r5)
        self.assertIn("请联系[姓名]", r5)
        self.assertIn("[电话]", r5)
        self.assertIn("[邮箱]", r5)

        # Verify assert_zero_pii catches unredacted PII
        with self.assertRaises(PIILeakError):
            assert_zero_pii("Contact me at leak@example.com")

    def test_generated_ids_are_not_read_as_phones(self) -> None:
        # uuid-hex IDs can hold 11 digits that look like a China mobile number.
        for text in ('"snapshot_id": "snp_18481345734d"', "clm_13812345678a", "rpt_x13912345678"):
            self.assertTrue(assert_zero_pii(text), text)
        for text in ("电话13812345678联系", "call 138 1234 5678 now", "(13812345678)"):
            with self.assertRaises(PIILeakError, msg=text):
                assert_zero_pii(text)
            redacted, count = redact_pii(text)
            self.assertGreater(count, 0, text)
            self.assertNotIn("1234", redacted.replace(" ", ""), text)


class TestPublishGatesCR14(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        self.db.apply_migrations()
        with self.db.transaction():
            self.db.execute(
                "INSERT INTO tenants (tenant_id, workspace_id, name) VALUES (?, ?, ?)",
                ("t1", "ws1", "Tenant One"),
            )
            self.db.execute(
                """
                INSERT INTO metric_snapshots (
                    snapshot_id, tenant_id, workspace_id, metric_name, object_id,
                    time_window, value, numerator, denominator, ci_low, ci_high,
                    caliber, param_version
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "snap_nps_1",
                    "t1",
                    "ws1",
                    "estimated_nps",
                    "prod_1",
                    "2026-Q1",
                    42.5,
                    85.0,
                    200.0,
                    36.0,
                    49.0,
                    "countable_model_human",
                    "v7.5.1",
                ),
            )

    def tearDown(self) -> None:
        self.db.close()

    def test_gate1_register_claims_and_gate3_mismatch_caught(self) -> None:
        claim_ids = register_claims(
            self.db,
            tenant_id="t1",
            workspace_id="ws1",
            claims=[
                {
                    "claim_id": "clm_nps_1",
                    "snapshot_id": "snap_nps_1",
                    "metric_name": "estimated_nps",
                    "object_id": "prod_1",
                    "time_window": "2026-Q1",
                    "value": 42.5,
                    "numerator": 85.0,
                    "denominator": 200.0,
                    "ci_low": 36.0,
                    "ci_high": 49.0,
                    "caliber": "countable_model_human",
                    "param_version": "v7.5.1",
                }
            ],
        )
        self.assertEqual(claim_ids, ["clm_nps_1"])

        # Exact match passes Gate 3
        self.assertTrue(
            assert_cross_page_consistency(
                self.db,
                tenant_id="t1",
                workspace_id="ws1",
                claim_ids=["clm_nps_1"],
                report_values={"clm_nps_1": 42.50005},
                tolerance=0.0001,
            )
        )

        # Injected mismatch (> 0.0001) MUST raise PublishGateError
        with self.assertRaises(PublishGateError):
            assert_cross_page_consistency(
                self.db,
                tenant_id="t1",
                workspace_id="ws1",
                claim_ids=["clm_nps_1"],
                report_values={"clm_nps_1": 42.55},
                tolerance=0.0001,
            )

        # Missing required 5-tuple field in Gate 1 MUST fail
        with self.assertRaises(PublishGateError):
            register_claims(
                self.db,
                tenant_id="t1",
                workspace_id="ws1",
                claims=[{"metric_name": "estimated_nps", "object_id": "prod_1", "time_window": "2026-Q1", "value": 10.0}],
            )

    def test_gate2_atomic_publish_and_rollback_on_failure(self) -> None:
        register_claims(
            self.db,
            tenant_id="t1",
            workspace_id="ws1",
            claims=[
                {
                    "claim_id": "clm_nps_1",
                    "snapshot_id": "snap_nps_1",
                    "metric_name": "estimated_nps",
                    "object_id": "prod_1",
                    "time_window": "2026-Q1",
                    "value": 42.5,
                    "numerator": 85.0,
                    "denominator": 200.0,
                    "ci_low": 36.0,
                    "ci_high": 49.0,
                    "caliber": "countable_model_human",
                    "param_version": "v7.5.1",
                }
            ],
        )

        with self.db.transaction():
            self.db.execute(
                """
                INSERT INTO reports (
                    report_id, tenant_id, workspace_id, template_code, version,
                    title, claim_ids_json, nps_estimate_disclaimer, param_version, publish_status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "rep_1",
                    "t1",
                    "ws1",
                    3,
                    1,
                    "Monthly NPS Benchmark",
                    json.dumps(["clm_nps_1"]),
                    "Estimated NPS derived from review ratings with 95% CI; not survey NPS.",
                    "v7.5.1",
                    "draft",
                ),
            )

        # Simulate App artifact sync failure -> MUST roll back both reports & app_artifact_pointers!
        def _failing_sync(_payload):
            raise RuntimeError("Simulated App artifact pointer sync outage")

        with self.assertRaises(RuntimeError):
            atomic_publish_report(
                self.db,
                tenant_id="t1",
                workspace_id="ws1",
                report_id="rep_1",
                report_values={"clm_nps_1": 42.5},
                artifact_sync_hook=_failing_sync,
            )

        rep_after_fail = self.db.tenant_select(
            "reports", tenant_id="t1", workspace_id="ws1", where="report_id = ?", params=("rep_1",)
        )[0]
        self.assertEqual(rep_after_fail["publish_status"], "draft")
        self.assertIsNone(rep_after_fail["app_artifact_pointer_id"])
        pointers = self.db.tenant_select("app_artifact_pointers", tenant_id="t1", workspace_id="ws1")
        self.assertEqual(pointers, [])

        # Now publish cleanly -> succeeds atomically
        published = atomic_publish_report(
            self.db,
            tenant_id="t1",
            workspace_id="ws1",
            report_id="rep_1",
            report_values={"clm_nps_1": 42.5},
        )
        self.assertEqual(published["publish_status"], "published")
        self.assertTrue(published["app_artifact_pointer_id"].startswith("art_"))

        rep_after_ok = self.db.tenant_select(
            "reports", tenant_id="t1", workspace_id="ws1", where="report_id = ?", params=("rep_1",)
        )[0]
        self.assertEqual(rep_after_ok["publish_status"], "published")
        self.assertEqual(rep_after_ok["app_artifact_pointer_id"], published["app_artifact_pointer_id"])

    def test_gate4_missing_build_red_card_alert(self) -> None:
        now = datetime(2026, 4, 10, 12, 0, 0, tzinfo=timezone.utc)
        overdue_ts = (now - timedelta(minutes=45)).isoformat()
        fresh_ts = (now - timedelta(minutes=10)).isoformat()

        with self.db.transaction():
            self.db.execute(
                """
                INSERT INTO scheduled_builds (
                    build_id, tenant_id, workspace_id, job_name, scheduled_at, status
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                ("bld_overdue", "t1", "ws1", "daily_voc_rollup", overdue_ts, "scheduled"),
            )
            self.db.execute(
                """
                INSERT INTO scheduled_builds (
                    build_id, tenant_id, workspace_id, job_name, scheduled_at, status
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                ("bld_fresh", "t1", "ws1", "hourly_sync", fresh_ts, "running"),
            )

        alerts = check_missing_build_alert(
            self.db, tenant_id="t1", workspace_id="ws1", now=now, threshold_minutes=30
        )
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["alert_level"], "RED_CARD")
        self.assertEqual(alerts[0]["build_id"], "bld_overdue")
        self.assertGreater(alerts[0]["overdue_minutes"], 30.0)


class TestAuthAndExpertRBAC(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        self.db.apply_migrations()
        with self.db.transaction():
            self.db.execute(
                "INSERT INTO tenants (tenant_id, workspace_id, name) VALUES (?, ?, ?)",
                ("t1", "ws1", "Tenant One"),
            )
            self.db.execute(
                """
                INSERT INTO expert_grants (
                    grant_id, tenant_id, workspace_id, expert_id, level,
                    decision_scope, scope_ref_id, granted_by, revoked_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "gr_revoked",
                    "t1",
                    "ws1",
                    "AGT-007",
                    3,
                    "product",
                    "prod_1",
                    "usr_admin",
                    "2026-04-09T08:00:00Z",
                ),
            )

    def tearDown(self) -> None:
        self.db.close()

    def test_a16_401_unauthenticated_rejection_and_valid_auth(self) -> None:
        token_store = {
            "tok_valid_123": {"tenant_id": "t1", "user_id": "usr_1", "role": "admin"},
            "tok_expired": {"tenant_id": "t1", "user_id": "usr_1", "role": "admin", "expired": True},
        }

        # Missing header -> 401
        with self.assertRaises(UnauthorizedError) as ctx1:
            authenticate_request({}, token_store)
        self.assertEqual(ctx1.exception.status_code, 401)

        # Bad token -> 401
        with self.assertRaises(UnauthorizedError) as ctx2:
            authenticate_request({"Authorization": "Bearer wrong_token"}, token_store)
        self.assertEqual(ctx2.exception.status_code, 401)

        # Expired token -> 401
        with self.assertRaises(UnauthorizedError) as ctx3:
            authenticate_request({"authorization": "Bearer tok_expired"}, token_store)
        self.assertEqual(ctx3.exception.status_code, 401)

        # Valid token -> returns (tenant_id, user_id, role)
        principal = authenticate_request({"Authorization": "Bearer tok_valid_123"}, token_store)
        self.assertEqual(principal, ("t1", "usr_1", "admin"))

    def test_level4_hard_strips_all_raw_quotes_and_pii_recursively(self) -> None:
        payload = {
            "product_id": "prod_1",
            "nps": 42.5,
            "author_name": "Alice Smith",
            "email": "alice@example.com",
            "evidences": [{"content_redacted": "Leaks badly", "raw_text": "Raw secret"}],
            "quotes": ["Quote 1", "Quote 2"],
            "nested_block": {
                "metric": 0.18,
                "content_redacted": "Should vanish",
                "raw_text": "Should also vanish",
                "phone": "+1-415-555-0199",
            },
        }
        result = serialize_for_expert(
            payload,
            grant_level=4,
            scope={"tenant_id": "t1", "workspace_id": "ws1", "expert_id": "AGT-001", "scope_ref_id": "prod_1"},
            db=self.db,
        )
        self.assertEqual(result["nps"], 42.5)
        self.assertEqual(result["nested_block"]["metric"], 0.18)
        for forbidden_key in ("evidences", "quotes", "author_name", "email"):
            self.assertNotIn(forbidden_key, result)
        for forbidden_nested in ("content_redacted", "raw_text", "phone"):
            self.assertNotIn(forbidden_nested, result["nested_block"])

    def test_level3_verifies_scope_and_re_redacts_pii(self) -> None:
        payload = {
            "product_id": "prod_1",
            "author": "Bob",
            "evidences": [
                {"content_redacted": "Call +1-415-555-0199 or email bob@example.com about 112-3456789-1234567"}
            ],
        }
        # Matching scope succeeds and re-redacts PII
        result = serialize_for_expert(
            payload,
            grant_level=3,
            scope={"tenant_id": "t1", "workspace_id": "ws1", "expert_id": "AGT-002", "scope_ref_id": "prod_1"},
            db=self.db,
        )
        self.assertNotIn("author", result)
        quote = result["evidences"][0]["content_redacted"]
        self.assertTrue(assert_zero_pii(quote))
        self.assertIn("[电话]", quote)
        self.assertIn("[邮箱]", quote)
        self.assertIn("[订单号]", quote)

        # Mismatched scope_ref_id MUST fail with 403
        with self.assertRaises(ForbiddenError) as ctx:
            serialize_for_expert(
                payload,
                grant_level=3,
                scope={"tenant_id": "t1", "workspace_id": "ws1", "expert_id": "AGT-002", "scope_ref_id": "prod_OTHER"},
                db=self.db,
            )
        self.assertEqual(ctx.exception.status_code, 403)

    def test_revoked_grant_raises_403_and_writes_audit_log(self) -> None:
        # 1. Direct DB grant verification catches revoked_at
        with self.assertRaises(ForbiddenError) as ctx1:
            verify_expert_grant(
                self.db,
                tenant_id="t1",
                workspace_id="ws1",
                expert_id="AGT-007",
                grant_id="gr_revoked",
            )
        self.assertEqual(ctx1.exception.status_code, 403)

        # 2. serialize_for_expert with revoked_at raises 403 and logs audit entry
        with self.assertRaises(ForbiddenError) as ctx2:
            serialize_for_expert(
                {"nps": 42.5},
                grant_level=4,
                scope={
                    "tenant_id": "t1",
                    "workspace_id": "ws1",
                    "expert_id": "AGT-007",
                    "grant_id": "gr_revoked",
                    "revoked_at": "2026-04-09T08:00:00Z",
                },
                db=self.db,
            )
        self.assertEqual(ctx2.exception.status_code, 403)

        logs = self.db.tenant_select("audit_logs", tenant_id="t1", workspace_id="ws1")
        denied_logs = [l for l in logs if l["status"] == "denied" and l["grant_id"] == "gr_revoked"]
        self.assertEqual(len(denied_logs), 2)


if __name__ == "__main__":
    unittest.main()
