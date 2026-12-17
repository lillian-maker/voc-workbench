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

    def _write_receipt(self, predictor: OpenAICompatiblePredictor, *, passed: bool = True, prd_passed: bool = True, override_prompt: str = "") -> Path:
        fp = predictor.binding_fingerprint()
        if override_prompt:
            fp["prompt_sha256"] = override_prompt
        doc = {
            "passed": passed,
            "prd_three_layer_gate": {"status": "passed" if prd_passed else "failed", "passed": prd_passed},
            "adapter_stats": fp,
        }
        p = Path(self.tmp.name) / f"receipt_{passed}_{prd_passed}_{override_prompt or 'ok'}.json"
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


if __name__ == "__main__":
    unittest.main()
