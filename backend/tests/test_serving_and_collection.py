"""Tests for §3.5 fail-closed TaggerRouter + serving gate binding, §2.2 collection ingestion,
and §3.7 canonical dataset registry.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.api.server import VocApiRouter
from backend.core.dataset_registry import DATASET_REGISTRY, get_dataset, list_datasets
from backend.core.db import Database
from backend.nlp.openai_predictor import OpenAICompatiblePredictor
from backend.nlp.serving import ServingGateError, tag_workspace_voices
from backend.nlp.tagger_router import ModelScorerNotConfiguredError, TaggerRouter
from backend.run_server import seed_demo_database


class FailClosedTaggerAndServingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Database(":memory:")
        self.db.apply_migrations()
        with self.db.transaction():
            self.db.execute(
                "INSERT INTO tenants(tenant_id, workspace_id, name, subscription_tier) VALUES (?,?,?,?)",
                ("tenant_live", "ws_live", "Live Brand", "starter"),
            )
            self.db.execute(
                "INSERT INTO users(user_id, tenant_id, workspace_id, display_name, email_hash, role) VALUES (?,?,?,?,?,?)",
                ("u_admin", "tenant_live", "ws_live", "Admin", "sha_admin", "admin"),
            )

    def tearDown(self) -> None:
        self.db.close()

    def _mock_predictor(self, *, model: str = "deepseek-chat") -> OpenAICompatiblePredictor:
        def ok_transport(url, headers, body, timeout_s):
            payload = {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "overall_sentiment": "negative",
                                    "proxy_nps": "detractor",
                                    "first_theme": "THM-PQ-01",
                                    "theme_ids": ["THM-PQ-01", "THM-PQ-10"],
                                    "theme_confidences": {"THM-PQ-01": 0.92, "THM-PQ-10": 0.86},
                                }
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 400, "completion_tokens": 70},
            }
            return 200, json.dumps(payload).encode("utf-8")

        return OpenAICompatiblePredictor.from_env(
            "deepseek",
            env={"DEEPSEEK_API_KEY": "sk-serving-mock"},
            model=model,
            transport=ok_transport,
        )

    def _write_receipt(
        self,
        predictor: OpenAICompatiblePredictor,
        *,
        passed: bool = True,
        prd_passed: bool = True,
        override_prompt: str = "",
        items: int = 246,
        coverage: float = 0.96,
        strict_closed_set: bool = True,
        gold_sha256: str = "a" * 64,
        min_tag_support: int = 30,
        verified_themes: int = 5,
        annotator_n: int = 246,
        missing_annotators: int = 0,
        failed_tags: list | None = None,
        force_tags_passed: bool | None = None,
        force_inter_passed: bool | None = None,
        tag_name: str = "ok",
    ) -> Path:
        fp = predictor.binding_fingerprint()
        if override_prompt:
            fp["prompt_sha256"] = override_prompt
        tags_ok = (
            force_tags_passed
            if force_tags_passed is not None
            else (prd_passed and verified_themes >= 4 and not failed_tags)
        )
        inter_ok = (
            force_inter_passed
            if force_inter_passed is not None
            else (prd_passed and missing_annotators == 0 and annotator_n >= items)
        )
        doc = {
            "items": items,
            "coverage": coverage,
            "strict_closed_set": strict_closed_set,
            "gold_sha256": gold_sha256,
            "passed": passed,
            "prd_three_layer_gate": {"status": "passed" if prd_passed else "failed", "passed": prd_passed},
            "inter_annotator": {
                "n": annotator_n,
                "total_items": items,
                "missing_annotators": missing_annotators,
                "kappa": 0.78,
                "passed": inter_ok,
            },
            "tags": {
                "min_tag_support": min_tag_support,
                "min_verified_themes": 4,
                "tags_with_support": verified_themes,
                "tags_passing_wilson": verified_themes,
                "failed_tags": list(failed_tags or []),
                "passed": tags_ok,
            },
            "thresholds": {
                "min_tag_support": min_tag_support,
                "min_coverage": 0.90,
                "min_verified_themes": 4,
            },
            "adapter_stats": fp,
        }
        p = Path(self.tmp.name) / f"receipt_{passed}_{prd_passed}_{override_prompt or tag_name}.json"
        p.write_text(json.dumps(doc), encoding="utf-8")
        return p

    def test_tagger_router_fails_closed_without_real_model_scorer(self) -> None:
        router = TaggerRouter()
        with self.assertRaises(ModelScorerNotConfiguredError):
            router.tag_batch([{"voice_id": "v1", "text": "charger overheat smoke"}])

    def test_serving_gate_blocks_unapproved_or_mismatched_and_succeeds_when_bound(self) -> None:
        predictor = self._mock_predictor()
        router = VocApiRouter(
            self.db,
            {"tok_admin": {"tenant_id": "tenant_live", "workspace_id": "ws_live", "user_id": "u_admin", "role": "admin"}},
            tagger_predictor=predictor,
        )

        # 1) Onboard a product -> creates persistent collection_jobs row
        st_ob, ob = router.handle_request(
            "POST",
            "/api/v1/workbench/onboarding/submit",
            headers={"Authorization": "Bearer tok_admin"},
            body={
                "own_product": {"url": "https://www.amazon.com/dp/B0LIVE0001", "title": "测试主力款"},
                "primary_goal": "safety_rating",
                "default_role": "产品",
            },
        )
        self.assertEqual(st_ob, 201)
        job_id = ob["collection_trigger"]["job_id"]
        own_pid = ob["own_product"]["product_id"]

        st_jobs, jobs = router.handle_request(
            "GET", "/api/v1/workbench/collections/jobs", headers={"Authorization": "Bearer tok_admin"}
        )
        self.assertEqual(st_jobs, 200)
        self.assertEqual(len(jobs["jobs"]), 1)
        self.assertEqual(jobs["jobs"][0]["job_id"], job_id)

        # 2) Ingest collected reviews with PII + duplicate -> redacts, deduplicates, moves overview to ready
        st_in, ing = router.handle_request(
            "POST",
            "/api/v1/workbench/collections/ingest",
            headers={"Authorization": "Bearer tok_admin"},
            body={
                "job_id": job_id,
                "items": [
                    {
                        "product_id": own_pid,
                        "external_review_id": "amz_r1",
                        "text": "USB-C cable overheated and smelled burnt. Reach me at buyer@example.com.",
                        "rating": 1,
                        "language": "en",
                    },
                    {
                        "product_id": own_pid,
                        "external_review_id": "amz_r1",  # duplicate!
                        "text": "USB-C cable overheated and smelled burnt.",
                        "rating": 1,
                        "language": "en",
                    },
                ],
            },
        )
        self.assertEqual(st_in, 201)
        self.assertEqual(ing["ingested_count"], 1)
        self.assertEqual(ing["duplicate_skipped_count"], 1)
        voices = self.db.tenant_select("voices", tenant_id="tenant_live", workspace_id="ws_live")
        self.assertEqual(len(voices), 1)
        self.assertNotIn("buyer@example.com", voices[0]["content_redacted"])

        # 3) Serving endpoint without approval returns 503 fail-closed
        st_deny, deny_body = router.handle_request(
            "POST", "/api/v1/workbench/tagging/run", headers={"Authorization": "Bearer tok_admin"}, body={}
        )
        self.assertEqual(st_deny, 503)
        self.assertEqual(deny_body["error"], "real_tagger_not_approved")

        # 4) Failed PRD gate or prompt drift MUST raise ServingGateError
        bad_prd_receipt = self._write_receipt(predictor, passed=True, prd_passed=False)
        with self.assertRaises(ServingGateError):
            tag_workspace_voices(
                self.db,
                tenant_id="tenant_live",
                workspace_id="ws_live",
                actor_id="u_admin",
                predictor=predictor,
                approval_enabled=True,
                receipt_path=bad_prd_receipt,
            )

        drifted_receipt = self._write_receipt(predictor, passed=True, prd_passed=True, override_prompt="deadbeef00000000")
        with self.assertRaises(ServingGateError):
            tag_workspace_voices(
                self.db,
                tenant_id="tenant_live",
                workspace_id="ws_live",
                actor_id="u_admin",
                predictor=predictor,
                approval_enabled=True,
                receipt_path=drifted_receipt,
            )

        # 5) Explicit approval + matching passed PRD receipt -> writes countable model labels into findings!
        good_receipt = self._write_receipt(predictor, passed=True, prd_passed=True)
        res = tag_workspace_voices(
            self.db,
            tenant_id="tenant_live",
            workspace_id="ws_live",
            actor_id="u_admin",
            predictor=predictor,
            approval_enabled=True,
            receipt_path=good_receipt,
        )
        self.assertEqual(res["status"], "completed")
        self.assertEqual(res["processed_voices"], 1)
        self.assertEqual(res["labels_written"], 2)

        labels = self.db.tenant_select("label_results", tenant_id="tenant_live", workspace_id="ws_live")
        self.assertEqual(len(labels), 2)
        self.assertTrue(all(lb["label_method"] == "model" and int(lb["is_countable"]) == 1 for lb in labels))
        self.assertTrue(all(predictor.prompt_sha256 in str(lb["model_version"]) for lb in labels))

        # Overview findings immediately surface the P0 safety finding from the newly written real model labels
        st_f, findings = router.handle_request(
            "GET", "/api/v1/workbench/findings", headers={"Authorization": "Bearer tok_admin"}
        )
        self.assertEqual(st_f, 200)
        self.assertGreaterEqual(len(findings["findings"]), 1)
        self.assertEqual(findings["findings"][0]["theme_id"], "THM-PQ-01")
        self.assertTrue(findings["findings"][0]["is_safety"])

    def test_serving_gate_rejects_toy_and_weakened_receipts(self) -> None:
        """Vectors 1 & 2 (+ contract bounds): 30-row toy receipt or min_tag_support=1 MUST be rejected."""
        import os
        from unittest import mock

        predictor = self._mock_predictor()
        router = VocApiRouter(
            self.db,
            {"tok_admin": {"tenant_id": "tenant_live", "workspace_id": "ws_live", "user_id": "u_admin", "role": "admin"}},
            tagger_predictor=predictor,
        )

        # Attack vectors: (label, receipt_kwargs, expected_msg_fragment)
        vectors = [
            ("toy_30_rows", {"items": 30, "annotator_n": 30}, "sample count 30 < required minimum 246"),
            ("weak_support_1", {"min_tag_support": 1}, "min_tag_support`=1 < required floor 30"),
            ("single_verified_theme", {"verified_themes": 1, "force_tags_passed": True}, "< required minimum 4"),
            ("partial_annotators", {"annotator_n": 50, "missing_annotators": 196, "force_inter_passed": True}, "dual-annotator coverage"),
            ("unclosed_set", {"strict_closed_set": False}, "strict_closed_set=True"),
            ("missing_gold_sha", {"gold_sha256": ""}, "gold_sha256"),
            ("low_coverage", {"coverage": 0.85}, "coverage 0.8500 < required floor 0.90"),
        ]

        for label, kwargs, expected_msg in vectors:
            receipt = self._write_receipt(predictor, tag_name=label, **kwargs)
            with self.assertRaises(ServingGateError, msg=label) as ctx:
                tag_workspace_voices(
                    self.db,
                    tenant_id="tenant_live",
                    workspace_id="ws_live",
                    actor_id="u_admin",
                    predictor=predictor,
                    approval_enabled=True,
                    receipt_path=receipt,
                )
            self.assertIn(expected_msg, str(ctx.exception), msg=label)

            # Also verify production HTTP endpoint enforces the exact same floor (503 fail-closed)
            with mock.patch.dict(
                os.environ,
                {"VOC_REAL_TAGGER_ENABLED": "true", "VOC_TAGGER_GATE_RECEIPT": str(receipt)},
                clear=False,
            ):
                status, body = router.handle_request(
                    "POST",
                    "/api/v1/workbench/tagging/run",
                    headers={"Authorization": "Bearer tok_admin"},
                    body={},
                )
            self.assertEqual(status, 503, msg=label)
            self.assertEqual(body["error"], "real_tagger_not_approved", msg=label)

        # End-to-end: an actual 36-row golden_eval report passing with --min-tag-support 1 MUST still fail serving gate
        from backend.nlp.golden_eval import GoldItem, Prediction, evaluate
        from backend.nlp.serving import verify_serving_gate_receipt

        toy_themes = ("THM-PQ-01", "THM-PQ-05", "THM-UD-03", "THM-CS-01")
        sent_nps = (("negative", "detractor"), ("neutral", "passive"), ("positive", "promoter"))
        toy_items = [
            GoldItem(
                f"toy_{i}",
                "sample",
                "en",
                sent_nps[i % 3][0],
                sent_nps[i % 3][1],
                frozenset({toy_themes[i % 4]}),
                first_theme=toy_themes[i % 4],
                annotator_a=toy_themes[i % 4],
                annotator_b=toy_themes[i % 4] if i % 10 else toy_themes[(i + 1) % 4],
            )
            for i in range(36)
        ]
        toy_report = evaluate(
            toy_items,
            lambda it: Prediction(it.sentiment, it.nps_class, it.tags or frozenset(), first_theme=it.first_theme),
            min_tag_support=1,
            min_verified_themes=4,
            require_prd_three_layer=True,
            gold_sha256="c" * 64,
            strict_closed_set=True,
        )
        toy_report["adapter_stats"] = predictor.binding_fingerprint()
        self.assertTrue(toy_report["passed"])
        toy_path = Path(self.tmp.name) / "real_toy_eval_report.json"
        toy_path.write_text(json.dumps(toy_report), encoding="utf-8")
        with self.assertRaises(ServingGateError):
            verify_serving_gate_receipt(toy_path, predictor.binding_fingerprint(), approval_enabled=True)

    def test_collection_ingest_rejects_cross_tenant_product_id(self) -> None:
        seed_demo_database(self.db)
        router = VocApiRouter(
            self.db,
            {"tok_live": {"tenant_id": "tenant_live", "workspace_id": "ws_live", "user_id": "u_admin", "role": "admin"}},
        )
        st, body = router.handle_request(
            "POST",
            "/api/v1/workbench/collections/ingest",
            headers={"Authorization": "Bearer tok_live"},
            body={
                "items": [{"product_id": "prod_ws_01", "text": "Attempted cross-tenant injection", "rating": 1}]
            },
        )
        self.assertEqual(st, 403)
        self.assertEqual(body["error"], "forbidden")

    def test_canonical_dataset_registry_integrity(self) -> None:
        codes = [s.dataset_code for s in DATASET_REGISTRY]
        self.assertEqual(len(codes), len(set(codes)))
        for spec in DATASET_REGISTRY:
            self.assertTrue(
                (PROJECT_ROOT / spec.consumer_module).exists(),
                f"Missing consumer module for {spec.dataset_code}: {spec.consumer_module}",
            )
        self.assertEqual(get_dataset("D08").status, "not_collected_in_test")
        self.assertEqual(get_dataset("D13").status, "snapshot_degraded")
        self.assertEqual(get_dataset("D16").name_cn, "Amazon 卖家反馈（Seller Feedback）")
        self.assertEqual(len(list_datasets()), len(DATASET_REGISTRY))

    def test_collection_ingest_reddit_social_domain_and_idempotent_replay(self) -> None:
        router = VocApiRouter(
            self.db,
            {"tok_admin": {"tenant_id": "tenant_live", "workspace_id": "ws_live", "user_id": "u_admin", "role": "admin"}},
        )
        st_ob, ob = router.handle_request(
            "POST",
            "/api/v1/workbench/onboarding/submit",
            headers={"Authorization": "Bearer tok_admin"},
            body={
                "own_product": {"url": "https://www.amazon.com/dp/B0SOCL0001", "title": "便携桌面风扇"},
                "primary_goal": "safety_rating",
                "default_role": "产品",
            },
        )
        self.assertEqual(st_ob, 201)
        own_pid = ob["own_product"]["product_id"]
        job_id = ob["collection_trigger"]["job_id"]

        reddit_batch = {
            "job_id": job_id,
            "items": [
                {
                    "product_id": own_pid,
                    "external_review_id": "t3_reddit_post_01",
                    "platform": "reddit",
                    "source_domain": "social",
                    "site": "reddit.com",
                    "country_code": "US",
                    "language": "en",
                    "occurred_at": "2026-12-10T09:15:00Z",
                    "text": "Mounting bracket rattles on thick standing desks; ping poster@example.org for photos.",
                }
            ],
        }
        st1, res1 = router.handle_request(
            "POST",
            "/api/v1/workbench/collections/ingest",
            headers={"Authorization": "Bearer tok_admin"},
            body=reddit_batch,
        )
        self.assertEqual(st1, 201)
        self.assertEqual(res1["ingested_count"], 1)
        self.assertEqual(res1["duplicate_skipped_count"], 0)

        voices = self.db.tenant_select("voices", tenant_id="tenant_live", workspace_id="ws_live")
        self.assertEqual(len(voices), 1)
        self.assertEqual(voices[0]["platform"], "reddit")
        self.assertEqual(voices[0]["source_domain"], "social")
        self.assertNotIn("poster@example.org", voices[0]["content_redacted"])

        # Second replay of identical batch must skip idempotently without duplicating rows
        st2, res2 = router.handle_request(
            "POST",
            "/api/v1/workbench/collections/ingest",
            headers={"Authorization": "Bearer tok_admin"},
            body=reddit_batch,
        )
        self.assertEqual(st2, 201)
        self.assertEqual(res2["ingested_count"], 0)
        self.assertEqual(res2["duplicate_skipped_count"], 1)
        self.assertEqual(
            len(self.db.tenant_select("voices", tenant_id="tenant_live", workspace_id="ws_live")),
            1,
        )

        # Public social domain must NOT leak into private_all slice
        st_priv, ov_priv = router.handle_request(
            "GET",
            "/api/v1/workbench/overview",
            headers={"Authorization": "Bearer tok_admin"},
            query_params={"source_domain": "private_all"},
        )
        self.assertEqual(st_priv, 200)
        self.assertEqual(ov_priv["total_voices"], 0)
        self.assertEqual(ov_priv["own_private_voices_count"], 0)

    def test_migration_0011_upgrades_legacy_voices_without_losing_child_rows(self) -> None:
        import sqlite3

        db_file = Path(self.tmp.name) / "legacy_pre_0011.sqlite"
        legacy_db = Database(str(db_file))
        self.addCleanup(legacy_db.close)

        mig_dir = PROJECT_ROOT / "backend" / "migrations"
        # Simulate pre-0011 schema without 'social' in 0001 and before 0011 existed
        for sql_path in sorted(mig_dir.glob("*.sql")):
            if sql_path.name.startswith("0011_"):
                continue
            sql_text = sql_path.read_text(encoding="utf-8")
            if sql_path.name.startswith("0001_"):
                sql_text = sql_text.replace(", 'social'", "")
            legacy_db.conn.executescript(sql_text)
        legacy_db.conn.execute("PRAGMA foreign_keys = ON;")

        with legacy_db.transaction():
            legacy_db.execute(
                "INSERT INTO tenants(tenant_id, workspace_id, name, subscription_tier) VALUES (?,?,?,?)",
                ("t_leg", "ws_leg", "Legacy Brand", "starter"),
            )
            legacy_db.execute(
                """
                INSERT INTO monitored_products(
                    product_id, tenant_id, workspace_id, slot_index, is_own_product,
                    platform, site, country_code, external_sku_or_asin, title
                ) VALUES (?,?,?,?,?,?,?,?,?,?)
                """,
                ("p_leg", "t_leg", "ws_leg", 0, 1, "amazon", "amazon.com", "US", "B0LEG00001", "Legacy Lamp"),
            )
            legacy_db.execute(
                """
                INSERT INTO oauth_connections(
                    connection_id, tenant_id, workspace_id, platform, shop_account_id, kms_token_ref
                ) VALUES (?,?,?,?,?,?)
                """,
                ("conn_leg", "t_leg", "ws_leg", "edesk", "acct_leg", "kms_leg"),
            )
            legacy_db.execute(
                """
                INSERT INTO theme_trees(
                    theme_id, tenant_id, workspace_id, layer, name_cn, name_en,
                    definition, dept_owner, risk_level, gate_status, confidence_floor
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """,
                ("THM-PQ-05", "t_leg", "ws_leg", "core", "核心功能", "Core", "Def", "R&D", "P1", "passed", 0.75),
            )
            legacy_db.execute(
                """
                INSERT INTO voices(
                    voice_id, tenant_id, workspace_id, product_id, source_domain,
                    platform, site, country_code, occurred_at, content_redacted,
                    pii_redacted_at, dedup_hash
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    "v_leg_1", "t_leg", "ws_leg", "p_leg", "buyer_message",
                    "edesk", "amazon.com", "US", "2026-12-01T00:00:00Z", "Switch failed.",
                    "2026-12-01T00:00:00Z", "dedup_leg_1",
                ),
            )
            legacy_db.execute(
                """
                INSERT INTO evidences(
                    evidence_id, tenant_id, workspace_id, voice_id, product_id,
                    source_domain, source_platform, fetched_at, content_redacted, pii_redacted_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    "ev_leg_1", "t_leg", "ws_leg", "v_leg_1", "p_leg",
                    "buyer_message", "edesk", "2026-12-01T00:00:00Z", "Switch failed.",
                    "2026-12-01T00:00:00Z",
                ),
            )
            legacy_db.execute(
                """
                INSERT INTO label_results(
                    label_id, tenant_id, workspace_id, voice_id, theme_id,
                    sentiment, confidence, label_method, is_countable, model_version
                ) VALUES (?,?,?,?,?,?,?,?,?,?)
                """,
                ("lb_leg_1", "t_leg", "ws_leg", "v_leg_1", "THM-PQ-05", "negative", 0.91, "model", 1, "m1"),
            )
            legacy_db.execute(
                """
                INSERT INTO connector_records(
                    record_id, tenant_id, workspace_id, connection_id, connector,
                    stream, external_ref_hash, voice_id
                ) VALUES (?,?,?,?,?,?,?,?)
                """,
                ("cr_leg_1", "t_leg", "ws_leg", "conn_leg", "edesk", "tickets", "ref_1", "v_leg_1"),
            )

        # Pre-0011 schema rejects 'social'
        with self.assertRaises(sqlite3.IntegrityError):
            legacy_db.execute(
                """
                INSERT INTO voices(
                    voice_id, tenant_id, workspace_id, product_id, source_domain,
                    platform, site, country_code, occurred_at, content_redacted,
                    pii_redacted_at, dedup_hash
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    "v_soc_fail", "t_leg", "ws_leg", "p_leg", "social",
                    "reddit", "reddit.com", "US", "2026-12-02T00:00:00Z", "Reddit thread.",
                    "2026-12-02T00:00:00Z", "dedup_soc_fail",
                ),
            )

        # Apply full migrations twice (verifying upgrade + idempotency + zero child cascade loss)
        legacy_db.apply_migrations()
        legacy_db.apply_migrations()

        self.assertEqual(legacy_db.fetch_all("PRAGMA foreign_key_check;"), [])
        self.assertEqual(len(legacy_db.tenant_select("voices", tenant_id="t_leg")), 1)
        self.assertEqual(len(legacy_db.tenant_select("evidences", tenant_id="t_leg")), 1)
        self.assertEqual(len(legacy_db.tenant_select("label_results", tenant_id="t_leg")), 1)
        self.assertEqual(len(legacy_db.tenant_select("connector_records", tenant_id="t_leg")), 1)

        # Now 'social' inserts cleanly
        legacy_db.execute(
            """
            INSERT INTO voices(
                voice_id, tenant_id, workspace_id, product_id, source_domain,
                platform, site, country_code, occurred_at, content_redacted,
                pii_redacted_at, dedup_hash
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                "v_soc_ok", "t_leg", "ws_leg", "p_leg", "social",
                "reddit", "reddit.com", "US", "2026-12-02T00:00:00Z", "Reddit thread.",
                "2026-12-02T00:00:00Z", "dedup_soc_ok",
            ),
        )
        self.assertEqual(len(legacy_db.tenant_select("voices", tenant_id="t_leg")), 2)


if __name__ == "__main__":
    unittest.main()
