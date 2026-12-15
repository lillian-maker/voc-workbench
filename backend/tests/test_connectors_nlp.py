"""Comprehensive unit tests for OAuth Connector Runtime (CR-08) and NLP Tagger + Gate (CR-04 + P15)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import sys
import threading
import time
import unittest
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence, Tuple
from urllib.parse import parse_qs, urlparse

# Ensure backend/ is importable regardless of current working directory
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from connectors.adapters import (
    AmazonCsvTransitionAdapter,
    N2UpgradeCalculator,
    SellerUploadAdapter,
    ShopifyAdapter,
    VoiceRecord,
    ZendeskAdapter,
)
from connectors.oauth_runtime import (
    ConnectionState,
    DisconnectManager,
    KmsDecryptionError,
    LocalEnvelopeKmsCipher,
    ReportPollState,
    SpApiAsyncReportPoller,
    TokenRecord,
    TokenRefreshLock,
    verify_webhook_hmac,
)
from nlp.tagger_router import (
    API2_MAX_CONCURRENCY,
    GoldEvalRecord,
    LabelResult,
    RuleLabelCountingViolation,
    TaggerRouter,
    ThemeDefinition,
    evaluate_gold_gate,
    load_core_themes,
)


class TestOAuthRuntime(unittest.TestCase):
    """Tests for CR-08 OAuth Runtime primitives."""

    def test_kms_encrypt_decrypt_roundtrip_and_cross_tenant_isolation(self) -> None:
        cipher = LocalEnvelopeKmsCipher(master_key=b"placeholder-master-key-32-bytes!")
        secret_token = "shpat_test_placeholder_0000"

        envelope = cipher.encrypt("tenant-alpha", secret_token)
        # Plaintext must never appear in stored envelope
        self.assertNotIn(secret_token, envelope)
        self.assertEqual(cipher.decrypt_str("tenant-alpha", envelope), secret_token)

        # Cross-tenant isolation: tenant-beta MUST NOT decrypt tenant-alpha's envelope
        with self.assertRaises(KmsDecryptionError):
            cipher.decrypt("tenant-beta", envelope)

        # Tampered ciphertext/tag must fail authentication
        tampered = envelope[:-2] + ("AA" if not envelope.endswith("AA") else "BB")
        with self.assertRaises(KmsDecryptionError):
            cipher.decrypt("tenant-alpha", tampered)

    def test_token_refresh_lock_prevents_thundering_herd(self) -> None:
        lock = TokenRefreshLock()
        cipher = LocalEnvelopeKmsCipher(master_key="unit-test-master-key-for-locks!")
        now = 1_700_000_000.0

        store: Dict[str, TokenRecord] = {
            "conn-1": TokenRecord(
                connection_id="conn-1",
                tenant_id="tenant-1",
                encrypted_access_token=cipher.encrypt("tenant-1", "expired-tok"),
                encrypted_refresh_token=cipher.encrypt("tenant-1", "ref-tok"),
                expires_at=now - 10.0,  # already expired
            )
        }
        refresh_calls = 0
        refresh_counter_lock = threading.Lock()
        barrier = threading.Barrier(5)

        def get_token(cid: str) -> TokenRecord:
            return store[cid]

        def refresh_fn(cid: str) -> TokenRecord:
            nonlocal refresh_calls
            time.sleep(0.05)  # simulate slow OAuth token endpoint
            with refresh_counter_lock:
                refresh_calls += 1
                version = refresh_calls
            fresh = TokenRecord(
                connection_id=cid,
                tenant_id="tenant-1",
                encrypted_access_token=cipher.encrypt("tenant-1", f"fresh-tok-{version}"),
                encrypted_refresh_token=cipher.encrypt("tenant-1", "ref-tok-2"),
                expires_at=now + 3600.0,
            )
            store[cid] = fresh
            return fresh

        results: List[TokenRecord] = []
        results_lock = threading.Lock()

        def worker() -> None:
            barrier.wait()
            tok = lock.get_or_refresh(
                "conn-1",
                get_token=get_token,
                refresh_fn=refresh_fn,
                now_fn=lambda: now,
            )
            with results_lock:
                results.append(tok)

        threads = [threading.Thread(target=worker) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5.0)

        self.assertEqual(len(results), 5)
        self.assertEqual(refresh_calls, 1, "5 concurrent threads must trigger only 1 actual refresh")
        decrypted_tokens = {cipher.decrypt_str("tenant-1", r.encrypted_access_token) for r in results}
        self.assertEqual(decrypted_tokens, {"fresh-tok-1"})

    def test_sp_api_async_report_poller_state_machine_and_backoff(self) -> None:
        recorded_delays: List[float] = []
        poller = SpApiAsyncReportPoller(
            base_delay_sec=1.5,
            backoff_factor=2.0,
            max_delay_sec=10.0,
            max_attempts=6,
            sleep_fn=recorded_delays.append,
        )

        statuses = iter(
            [
                {"status": "SUBMITTED"},
                {"status": "IN_PROGRESS"},
                {"status": "IN_PROGRESS"},
                {"status": "DONE", "reportDocumentId": "amzn1.spdoc.1.4.xyz"},
            ]
        )
        res = poller.poll("rep-100", lambda _rid: next(statuses))
        self.assertEqual(res.final_state, ReportPollState.DONE)
        self.assertEqual(res.document_id, "amzn1.spdoc.1.4.xyz")
        self.assertEqual(res.attempts, 4)
        self.assertEqual(
            res.transitions,
            (ReportPollState.SUBMITTED, ReportPollState.IN_PROGRESS, ReportPollState.DONE),
        )
        self.assertEqual(recorded_delays, [1.5, 3.0, 6.0])

        # FATAL terminal state stops immediately
        fatal_res = poller.poll("rep-101", lambda _rid: {"status": "FATAL", "errorMessage": "quota"})
        self.assertEqual(fatal_res.final_state, ReportPollState.FATAL)
        self.assertEqual(fatal_res.error_message, "quota")

    def test_webhook_hmac_verification(self) -> None:
        secret = "whsec_shopify_test_key"
        body = b'{"id": 12345, "topic": "orders/create"}'
        digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).digest()
        valid_b64 = base64.b64encode(digest).decode("ascii")
        valid_hex = "sha256=" + digest.hex()

        self.assertTrue(verify_webhook_hmac(secret, body, valid_b64))
        self.assertTrue(verify_webhook_hmac(secret, body, valid_hex))
        self.assertFalse(verify_webhook_hmac(secret, body, "invalid-signature"))
        self.assertFalse(verify_webhook_hmac(secret, body + b" ", valid_b64))
        self.assertFalse(verify_webhook_hmac(secret, body, None))

    def test_disconnect_manager_cascade_purge_and_retain(self) -> None:
        events: List[str] = []

        class FakeJobs:
            def stop_jobs(self, tenant_id: str, connection_id: str) -> Sequence[str]:
                events.append(f"stop_jobs:{tenant_id}:{connection_id}")
                return ("job-sync-1", "job-sync-2")

        class FakeRevoker:
            def revoke_tokens(self, tenant_id: str, connection_id: str) -> bool:
                events.append(f"revoke_tokens:{tenant_id}:{connection_id}")
                return True

        class FakePurger:
            def purge_connection_data(self, tenant_id: str, connection_id: str) -> int:
                events.append(f"purge_data:{tenant_id}:{connection_id}")
                return 428

        mgr = DisconnectManager(FakeJobs(), FakeRevoker(), FakePurger())
        mgr.register_active("conn-del")
        mgr.register_active("conn-ret")

        res_del = mgr.disconnect("conn-del", "tenant-a", delete_data=True)
        self.assertEqual(res_del.final_state, ConnectionState.REVOKED_DELETED)
        self.assertEqual(res_del.stopped_job_ids, ("job-sync-1", "job-sync-2"))
        self.assertTrue(res_del.tokens_revoked)
        self.assertEqual(res_del.purged_record_count, 428)
        self.assertFalse(res_del.retained_data)
        self.assertEqual(
            res_del.state_history,
            (ConnectionState.ACTIVE, ConnectionState.DISCONNECTING, ConnectionState.REVOKED_DELETED),
        )
        self.assertEqual(
            events,
            [
                "stop_jobs:tenant-a:conn-del",
                "revoke_tokens:tenant-a:conn-del",
                "purge_data:tenant-a:conn-del",
            ],
        )

        # Retain path should NOT call purge_connection_data
        events.clear()
        res_ret = mgr.disconnect("conn-ret", "tenant-a", delete_data=False)
        self.assertEqual(res_ret.final_state, ConnectionState.REVOKED_RETAINED)
        self.assertEqual(res_ret.purged_record_count, 0)
        self.assertTrue(res_ret.retained_data)
        self.assertNotIn("purge_data:tenant-a:conn-ret", events)

        # Re-disconnecting a terminal connection must raise ValueError
        with self.assertRaises(ValueError):
            mgr.disconnect("conn-del", "tenant-a", delete_data=True)


class TestPlatformAdaptersAndN2(unittest.TestCase):
    """Tests for Shopify, Zendesk, Amazon CSV transition, Seller CSVs, and N2 upgrade calculator."""

    def test_shopify_adapter_oauth_and_normalizers(self) -> None:
        url = ShopifyAdapter.build_oauth_url(
            shop_domain="acme-gear.myshopify.com",
            client_id="cid_123",
            redirect_uri="https://voc.example.com/cb/shopify",
            state="st_xyz",
        )
        parsed = urlparse(url)
        qs = parse_qs(parsed.query)
        self.assertEqual(parsed.netloc, "acme-gear.myshopify.com")
        self.assertEqual(qs["scope"], ["read_orders,read_returns,read_fulfillments"])

        order_v = ShopifyAdapter.normalize_order(
            "t1",
            {
                "id": 9001,
                "created_at": "2025-05-01T10:00:00Z",
                "note": "Gift wrap requested",
                "line_items": [{"sku": "SKU-01"}],
                "financial_status": "paid",
            },
        )
        self.assertEqual(order_v.source_code, "D09")
        self.assertEqual(order_v.sku, "SKU-01")

        ret_v = ShopifyAdapter.normalize_return(
            "t1",
            {
                "id": 7001,
                "sku": "SKU-01",
                "return_reason": "DEFECTIVE",
                "return_reason_note": "Battery won't hold charge",
                "created_at": "2025-05-04T12:00:00Z",
            },
        )
        self.assertEqual(ret_v.source_code, "D10")
        self.assertIn("Battery", ret_v.text)

        rev_v = ShopifyAdapter.normalize_judgeme_review(
            "t1",
            {
                "id": 555,
                "product_external_id": "SKU-01",
                "title": "Love it",
                "body": "Works great and sturdy",
                "rating": 5,
                "created_at": "2025-05-06T08:00:00Z",
                "verified": "buyer",
            },
        )
        self.assertEqual(rev_v.source_code, "D11")
        self.assertEqual(rev_v.rating, 5.0)

    def test_zendesk_adapter_oauth_and_pre_purchase_qa(self) -> None:
        url = ZendeskAdapter.build_oauth_url(
            subdomain="acmehelp",
            client_id="zd_cid",
            redirect_uri="https://voc.example.com/cb/zendesk",
            state="st_zd",
        )
        qs = parse_qs(urlparse(url).query)
        self.assertEqual(qs["scope"], ["read"])

        qa_voice = ZendeskAdapter.normalize_ticket(
            "t1",
            {
                "id": 8801,
                "subject": "Does this fit 2024 Model Y?",
                "description": "Checking compatibility before buying.",
                "tags": ["pre_purchase", "website_chat"],
                "sku": "SKU-MY",
                "created_at": "2025-05-02T09:00:00Z",
            },
        )
        self.assertTrue(qa_voice.is_pre_purchase_qa)
        self.assertEqual(qa_voice.source_code, "D18")
        self.assertEqual(qa_voice.record_type, "pre_purchase_qa")

        support_voice = ZendeskAdapter.normalize_ticket(
            "t1",
            {
                "id": 8802,
                "subject": "Warranty replacement",
                "description": "Unit stopped charging after 2 months.",
                "tags": ["warranty"],
                "sku": "SKU-MY",
                "created_at": "2025-05-03T09:00:00Z",
            },
        )
        self.assertFalse(support_voice.is_pre_purchase_qa)
        self.assertEqual(support_voice.source_code, "D13")

    def test_amazon_csv_transition_adapter_validation_and_pii_stripping(self) -> None:
        csv_d16 = (
            "order-id,date,rating,comments,buyer-email,buyer-name,ship-address-1,sku\n"
            "111-222,2025-05-01,5,Fast delivery!,alice@example.com,Alice Smith,123 Main St,SKU-A\n"
            "111-223,2025-05-02,9,Bad rating value,bob@example.com,Bob Jones,456 Oak Ave,SKU-B\n"
            "111-224,2025-05-03,2,,carol@example.com,Carol Lee,789 Pine Rd,SKU-C\n"
        )
        res = AmazonCsvTransitionAdapter.parse_csv("t1", "D16", csv_d16)
        self.assertTrue(res.is_valid_schema)
        self.assertEqual(len(res.valid_records), 1)
        self.assertEqual(len(res.row_errors), 2)
        self.assertEqual(res.row_errors[0].row_number, 3)
        self.assertEqual(res.row_errors[0].error_code, "INVALID_RATING")
        self.assertEqual(res.row_errors[1].row_number, 4)
        self.assertEqual(res.row_errors[1].error_code, "REQUIRED_FIELD_EMPTY")

        # Verify buyer PII columns were detected and stripped from metadata
        self.assertIn("buyer-email", res.stripped_pii_columns)
        self.assertIn("buyer-name", res.stripped_pii_columns)
        self.assertIn("ship-address-1", res.stripped_pii_columns)
        rec: VoiceRecord = res.valid_records[0]
        serialized = json.dumps(rec.metadata)
        self.assertNotIn("alice@example.com", serialized)
        self.assertNotIn("Alice Smith", serialized)
        self.assertNotIn("123 Main St", serialized)

        # Missing required columns returns schema error
        bad_schema = AmazonCsvTransitionAdapter.parse_csv("t1", "D09", "amazon-order-id,sku\n1,SKU-1\n")
        self.assertFalse(bad_schema.is_valid_schema)
        self.assertIn("purchase-date", bad_schema.missing_required_columns)

    def test_seller_upload_adapter_d27_d14_d23_d24(self) -> None:
        d27 = SellerUploadAdapter.parse_csv(
            "t1",
            "D27",
            "batch_id,sku,production_date,factory_name,quantity\nB-01,SKU-1,2025-01-10,SZ-Plant-A,500\nB-02,SKU-1,2025-02-10,SZ-Plant-A,-5\n",
        )
        self.assertEqual(len(d27.valid_records), 1)
        self.assertEqual(len(d27.row_errors), 1)

        d14 = SellerUploadAdapter.parse_csv(
            "t1",
            "D14",
            "response_id,sku,nps_score,comment,submitted_at\nR1,SKU-1,10,Amazing,2025-05-01\nR2,SKU-1,12,Out of range,2025-05-02\n",
        )
        self.assertEqual(len(d14.valid_records), 1)
        self.assertEqual(d14.valid_records[0].metadata["nps_segment"], "promoter")
        self.assertEqual(len(d14.row_errors), 1)

        d23 = SellerUploadAdapter.parse_csv(
            "t1",
            "D23",
            "sku,capability_tag,category,spec_value\nSKU-1,IPX7 Waterproof,Durability,1m/30min\n",
        )
        self.assertEqual(len(d23.valid_records), 1)
        self.assertEqual(d23.valid_records[0]["capability_tag"], "IPX7 Waterproof")

        d24 = SellerUploadAdapter.parse_csv(
            "t1",
            "D24",
            "sku,unit_cost,currency,effective_date,return_handling_cost\nSKU-1,18.50,usd,2025-01-01,3.25\nSKU-2,-1,usd,2025-01-01,0\n",
        )
        self.assertEqual(len(d24.valid_records), 1)
        self.assertEqual(d24.valid_records[0]["currency"], "USD")
        self.assertEqual(len(d24.row_errors), 1)

    def test_n2_upgrade_calculator_preview_and_diff(self) -> None:
        calc = N2UpgradeCalculator()
        preview = calc.preview_platform_upgrade(current_sources=["D09", "D10"], platform="zendesk")
        self.assertEqual(preview.newly_unlocked_sources, ("D13", "D18"))
        # Unlocks CONC-03 (D13), CONC-04 (D18), and CONC-10 (D13+D18+D10)
        self.assertEqual(preview.gap_closure_count, 3)
        self.assertEqual(preview.summary_cn, "接入该平台预计可补齐 3 项结论缺口")

        diff = calc.compute_upgrade_diff(
            before_sources=["D09", "D10"],
            after_sources=["D09", "D10", "D13", "D18"],
        )
        self.assertEqual(diff.gap_closure_count, 3)
        self.assertEqual(set(diff.newly_unlocked_conclusions), {"CONC-03", "CONC-04", "CONC-10"})
        self.assertGreater(diff.coverage_after, diff.coverage_before)


class TestNlpThemesTaggerAndGate(unittest.TestCase):
    """Tests for 60-theme catalog, CR-04 TaggerRouter, P15 invariant, and 3-layer Gold Gate."""

    def test_themes_60_core_catalog_completeness(self) -> None:
        themes = load_core_themes()
        self.assertEqual(len(themes), 60)

        domain_counts = Counter(t.domain for t in themes.values())
        self.assertEqual(
            dict(domain_counts),
            {
                "Product Quality & Safety": 12,
                "Usability & Design": 10,
                "Value & Pricing": 8,
                "Logistics & Packaging": 10,
                "Customer Service & Warranty": 10,
                "Marketing & Expectation Gap": 10,
            },
        )
        valid_risks = {"P0", "P1", "P2", "P3"}
        for tid, t in themes.items():
            self.assertTrue(t.name_cn and t.name_en and t.definition and t.dept_owner)
            self.assertIn(t.risk_level, valid_risks)
            self.assertGreaterEqual(t.confidence_floor, 0.70, f"{tid} floor < 0.70")

    def test_hard_routing_api1_vs_api2_and_concurrency_cap(self) -> None:
        def slow_scorer(
            voice_id: str,
            text: str,
            candidates: Sequence[str],
            catalog: Mapping[str, ThemeDefinition],
        ) -> List[Tuple[str, float, str]]:
            time.sleep(0.03)
            return [("THM-LP-01", 0.88, "model_closed_set")]

        router = TaggerRouter(model_scorer=slow_scorer, api2_concurrency=4)

        # <= 10 items -> API2 with concurrency <= 4
        small_items = [{"voice_id": f"v-{i}", "text": "slow shipping delayed"} for i in range(10)]
        res_small = router.tag_batch(small_items)
        self.assertEqual(res_small.route, "API2")
        self.assertEqual(res_small.item_count, 10)
        self.assertLessEqual(res_small.peak_concurrency, API2_MAX_CONCURRENCY)
        self.assertGreaterEqual(res_small.peak_concurrency, 2)

        # > 10 items -> API1 async batch queue
        batch_items = [{"voice_id": f"b-{i}", "text": "slow shipping delayed"} for i in range(11)]
        res_batch = router.tag_batch(batch_items)
        self.assertEqual(res_batch.route, "API1")
        self.assertEqual(res_batch.item_count, 11)
        self.assertIsNotNone(res_batch.api1_batch_job_id)
        self.assertEqual(len(router.api1_batch_queue), 1)

        # Reject invalid API2 concurrency > 4
        with self.assertRaises(ValueError):
            TaggerRouter(api2_concurrency=5)

    def test_p15_rule_never_counted_invariant(self) -> None:
        # Directly constructing a countable LabelResult with label_method='rule' MUST fail
        with self.assertRaises(RuleLabelCountingViolation):
            LabelResult(
                voice_id="v-1",
                theme_id="THM-PQ-01",
                confidence=0.95,
                label_method="rule",
                applied_threshold=0.85,
            )

        # Rule recall generates candidate_themes only; if model scorer returns nothing, 0 countable labels
        empty_model_router = TaggerRouter(model_scorer=lambda *_args: [])
        out = empty_model_router.tag_batch([{"voice_id": "v-p15", "text": "charger overheat smoke"}])
        self.assertIn("THM-PQ-01", out.outputs[0].candidate_themes)
        self.assertEqual(len(out.outputs[0].label_results), 0)

        # A rogue scorer returning label_method='rule' MUST raise RuleLabelCountingViolation
        rogue_router = TaggerRouter(
            model_scorer=lambda *_args: [("THM-PQ-01", 0.92, "rule")]
        )
        with self.assertRaises(RuleLabelCountingViolation):
            rogue_router.tag_batch([{"voice_id": "v-rogue", "text": "overheat"}])

    def test_confidence_floor_and_5pct_review_sampling_in_070_080_band(self) -> None:
        # Theme THM-UD-02 has confidence_floor=0.70; predictions at 0.75 fall in [0.70, 0.80)
        def mid_band_scorer(
            voice_id: str,
            text: str,
            candidates: Sequence[str],
            catalog: Mapping[str, ThemeDefinition],
        ) -> List[Tuple[str, float, str]]:
            return [
                ("THM-UD-02", 0.75, "model_closed_set"),  # accepted & eligible for 5% sampling
                ("THM-PQ-01", 0.80, "model_closed_set"),  # dropped: floor is 0.85
                ("THM-LP-08", 0.91, "model_closed_set"),  # accepted, >= 0.80 so NOT sampled
            ]

        router = TaggerRouter(model_scorer=mid_band_scorer)
        items = [{"voice_id": f"voice-{i:04d}", "text": "manual unclear"} for i in range(400)]
        res = router.tag_batch(items)

        # Verify THM-PQ-01 was dropped due to 0.85 floor while THM-UD-02 and THM-LP-08 were kept
        first_themes = {lbl.theme_id for lbl in res.outputs[0].label_results}
        self.assertEqual(first_themes, {"THM-UD-02", "THM-LP-08"})

        # Only THM-UD-02 (0.75) should ever appear in human_review_queue, at ~5% rate (approx 20 of 400)
        self.assertTrue(all(item.theme_id == "THM-UD-02" for item in res.human_review_queue))
        self.assertGreaterEqual(len(res.human_review_queue), 8)
        self.assertLessEqual(len(res.human_review_queue), 36)

        # Deterministic: re-running yields exact same sampled voice_ids
        router2 = TaggerRouter(model_scorer=mid_band_scorer)
        res2 = router2.tag_batch(items)
        self.assertEqual(
            [r.voice_id for r in res.human_review_queue],
            [r.voice_id for r in res2.human_review_queue],
        )

    def test_evaluate_gold_gate_pass_and_fail_cases(self) -> None:
        # PASS case: 3 themes, 40 samples each (120 total), 38/40 hits per theme (95% hit rate)
        # Wilson 95% lower bound for 38/40 is ~0.835 >= 0.70, kappa ~0.925 >= 0.61
        themes = ("THM-PQ-05", "THM-LP-01", "THM-CS-01")
        pass_records: List[GoldEvalRecord] = []
        idx = 0
        for t_idx, tid in enumerate(themes):
            for k in range(40):
                pred = tid if k < 38 else themes[(t_idx + 1) % len(themes)]
                pass_records.append(GoldEvalRecord(f"g-{idx}", tid, pred))
                idx += 1

        pass_report = evaluate_gold_gate(pass_records)
        self.assertTrue(pass_report.passed, f"Expected pass, got failures: {pass_report.failure_reasons}")
        self.assertTrue(pass_report.hit_rate_passed)
        self.assertTrue(pass_report.kappa_passed)
        self.assertTrue(pass_report.wilson_passed)
        self.assertGreaterEqual(pass_report.overall_hit_rate, 0.90)
        self.assertGreaterEqual(pass_report.cohens_kappa, 0.85)
        self.assertEqual(pass_report.failed_themes, ())

        # FAIL case 1: One theme fails Wilson 95% lower bound even though overall hit rate & kappa pass
        wilson_fail_records = list(pass_records)
        # Add 10 samples of THM-VP-01 with 7/10 hits -> 0.70 raw hit rate, Wilson lower ~0.397 < 0.70
        for k in range(10):
            pred = "THM-VP-01" if k < 7 else "THM-LP-01"
            wilson_fail_records.append(GoldEvalRecord(f"w-{k}", "THM-VP-01", pred))

        fail_w_report = evaluate_gold_gate(wilson_fail_records)
        self.assertFalse(fail_w_report.passed)
        self.assertTrue(fail_w_report.hit_rate_passed)
        self.assertTrue(fail_w_report.kappa_passed)
        self.assertFalse(fail_w_report.wilson_passed)
        self.assertEqual(fail_w_report.failed_themes, ("THM-VP-01",))

        # FAIL case 2: Low overall hit rate & low kappa
        bad_records = [
            GoldEvalRecord(f"bad-{i}", themes[i % 3], themes[(i + 1) % 3]) for i in range(30)
        ]
        fail_all_report = evaluate_gold_gate(bad_records)
        self.assertFalse(fail_all_report.passed)
        self.assertFalse(fail_all_report.hit_rate_passed)
        self.assertFalse(fail_all_report.kappa_passed)
        self.assertFalse(fail_all_report.wilson_passed)


if __name__ == "__main__":
    unittest.main()
