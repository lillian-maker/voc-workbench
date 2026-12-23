"""Batch 2 audit remediation tests: human label correction write-back, immutable handoff snapshots,
per-action effect attribution with null empty weeks, composite priority & competitor-gap opportunities,
structured query filters, and backward-compatible aspect-level sentiment (ABSA)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.analytics.workspace_views import build_effect_attribution_series
from backend.api.server import VocApiRouter
from backend.core.db import Database
from backend.nlp.openai_predictor import OpenAICompatiblePredictor
from backend.nlp.serving import tag_workspace_voices
from backend.run_server import seed_demo_database


class AuditBatch2Test(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        seed_demo_database(self.db)
        self.router = VocApiRouter(
            self.db,
            {
                "tok_admin": {
                    "tenant_id": "tenant_ws",
                    "workspace_id": "ws_main",
                    "user_id": "user_owner",
                    "role": "admin",
                },
                "tok_viewer": {
                    "tenant_id": "tenant_ws",
                    "workspace_id": "ws_main",
                    "user_id": "user_viewer",
                    "role": "viewer",
                },
            },
        )
        self.h_admin = {"Authorization": "Bearer tok_admin"}
        self.h_viewer = {"Authorization": "Bearer tok_viewer"}

    def _get(self, path: str, query_params=None, headers=None):
        st, res = self.router.handle_request(
            "GET", path, headers=headers or self.h_admin, query_params=query_params
        )
        return st, res

    def _post(self, path: str, body=None, headers=None):
        return self.router.handle_request(
            "POST", path, headers=headers or self.h_admin, body=body or {}
        )

    def test_human_label_correction_writes_back_and_updates_live_counts(self) -> None:
        # Viewer must be blocked with 403
        st_v, _ = self._post(
            "/api/v1/workbench/labels/correct",
            {"voice_id": "v_02", "theme_id": "THM-PQ-01", "sentiment": "negative"},
            headers=self.h_viewer,
        )
        self.assertEqual(st_v, 403)

        # Themes catalog endpoint works
        st_t, themes_res = self._get("/api/v1/workbench/themes")
        self.assertEqual(st_t, 200)
        self.assertEqual(len(themes_res["themes"]), 60)

        # Before correction: read THM-PQ-01 and THM-PQ-05 counts on prod_ws_01
        _, detail_before = self._get("/api/v1/workbench/products/prod_ws_01")
        before_map = {t["theme_id"]: t for t in detail_before["themes"]}
        # v_02 starts on themes[4] = THM-PQ-05 (negative)
        orig_row = self.db.fetch_one("SELECT theme_id, sentiment FROM label_results WHERE voice_id = 'v_02'")
        orig_tid = str(orig_row["theme_id"])
        target_tid = "THM-PQ-01" if orig_tid != "THM-PQ-01" else "THM-PQ-02"
        orig_before_cnt = before_map[orig_tid]["samples"]
        target_before_cnt = before_map.get(target_tid, {}).get("samples", 0)

        # Correct v_02 to target_tid with positive sentiment
        st_c, corr = self._post(
            "/api/v1/workbench/labels/correct",
            {
                "voice_id": "v_02",
                "previous_theme_id": orig_tid,
                "theme_id": target_tid,
                "sentiment": "positive",
            },
        )
        self.assertEqual(st_c, 200, corr)
        self.assertEqual(corr["label_method"], "human")
        self.assertEqual(corr["is_countable"], 1)
        self.assertEqual(corr["theme_id"], target_tid)

        # Live product detail immediately reflects the human correction
        _, detail_after = self._get("/api/v1/workbench/products/prod_ws_01")
        after_map = {t["theme_id"]: t for t in detail_after["themes"]}
        self.assertEqual(after_map.get(orig_tid, {}).get("samples", 0), orig_before_cnt - 1)
        self.assertEqual(after_map[target_tid]["samples"], target_before_cnt + 1)

        # DB row is marked label_method='human' & api_route='HUMAN'
        row_after = self.db.fetch_one("SELECT label_method, api_route, is_countable FROM label_results WHERE voice_id = 'v_02'")
        self.assertEqual(row_after["label_method"], "human")
        self.assertEqual(row_after["api_route"], "HUMAN")
        self.assertEqual(row_after["is_countable"], 1)

    def test_handoff_snapshot_and_action_specific_attribution_with_null_empty_weeks(self) -> None:
        # Handoff a specific (product_id, theme_id) with a cause note containing PII -> PII redacted
        st_h, handed = self._post(
            "/api/v1/workbench/actions/handoff",
            {
                "product_id": "prod_ws_01",
                "theme_id": "THM-PQ-01",
                "title": "USB-C 充电口过热改良",
                "severity": "P0",
                "item_type": "risk",
                "confirmed_cause_note": "排查批次 B2026，联系人 qa@example.com 已确认电源 IC 温升偏高",
            },
        )
        self.assertEqual(st_h, 201, handed)
        action_id = handed["action_id"]
        snap = handed["baseline_snapshot"]
        self.assertIsNotNone(snap["baseline_rate_pct"])
        self.assertGreater(snap["baseline_samples"], 0)
        self.assertNotIn("qa@example.com", snap["confirmed_cause_note"])

        # Mark launched at 2026-12-12 and ingest post-launch positive reviews
        st_s, _ = self._post(
            f"/api/v1/workbench/actions/{action_id}/status",
            {"app_status": "launched", "launched_at": "2026-12-12T00:00:00Z"},
        )
        self.assertEqual(st_s, 200)

        with self.db.transaction():
            for i in range(4):
                vid = f"v_post_{i}"
                self.db.execute(
                    """INSERT INTO voices(
                        voice_id, tenant_id, workspace_id, product_id, source_domain,
                        platform, site, country_code, source_lang, locale, occurred_at,
                        rating, is_own_product, is_vine, content_redacted, translated_zh,
                        translated_en, pii_redacted_at, pii_findings_count, dedup_hash
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        vid, "tenant_ws", "ws_main", "prod_ws_01", "review",
                        "amazon", "amazon.com", "US", "en", "en-US", f"2026-12-{15 + i:02d}T09:00:00Z",
                        5, 1, 0, "Stays cool overnight after charging.", "整夜充电也很凉爽不发烫。",
                        "Stays cool overnight after charging.", "2026-12-18T09:00:00Z", 0, f"hash_{vid}",
                    ),
                )
                self.db.execute(
                    """INSERT INTO label_results(
                        label_id, tenant_id, workspace_id, voice_id, theme_id,
                        sentiment, intensity, intent, persona, confidence,
                        label_method, is_countable, model_version, api_route
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        f"lbl_{vid}", "tenant_ws", "ws_main", vid, "THM-PQ-01",
                        "positive", 4, "praise", "parent", 0.94, "model", 1, "v7.5.1", "API1",
                    ),
                )

        st_a, act_res = self._get("/api/v1/workbench/actions", {"action_id": action_id})
        self.assertEqual(st_a, 200)
        sel_attr = act_res["selected_action_attribution"]
        self.assertEqual(sel_attr["action_id"], action_id)
        self.assertEqual(sel_attr["theme_id"], "THM-PQ-01")
        self.assertTrue(sel_attr["has_intervention"])
        self.assertEqual(sel_attr["before_rate_pct"], round(snap["baseline_rate_pct"], 1))
        self.assertEqual(sel_attr["after_rate_pct"], 0.0)
        self.assertLess(sel_attr["own_delta_pp"], 0.0)
        self.assertGreater(len(sel_attr["before_quotes"]), 0)
        self.assertGreater(len(sel_attr["after_quotes"]), 0)
        # Empty weeks MUST be None (never fabricated with average)
        empty_weeks = [pt for pt in sel_attr["series"] if pt["own_samples"] == 0]
        self.assertTrue(all(pt["treatment"] is None for pt in empty_weeks))

        # Verify build_effect_attribution_series also leaves empty weeks as None
        sparse = build_effect_attribution_series(
            [{"product_id": "p0", "is_own_product": 1}],
            [{"voice_id": "v1", "product_id": "p0", "occurred_at": "2026-12-20T00:00:00Z", "rating": 5}],
            [],
            [],
            weeks=7,
        )
        self.assertEqual(len(sparse["series"]), 7)
        self.assertEqual(sum(1 for pt in sparse["series"] if pt["treatment"] is not None), 1)
        self.assertEqual(sum(1 for pt in sparse["series"] if pt["treatment"] is None), 6)

    def test_composite_priority_sub_issues_and_competitor_gap_opportunities(self) -> None:
        st, ov = self._get("/api/v1/workbench/overview", {"all": "1"})
        self.assertEqual(st, 200)
        urgent = [f for f in ov["findings"] if f["layer"] == "urgent"]
        self.assertTrue(urgent[0]["is_safety"])
        self.assertIn("priority_reason", urgent[0])
        self.assertIn("priority_score", urgent[0])
        self.assertIsInstance(urgent[0]["sub_issues"], list)
        # Strict PRD sub-cluster guardrail: theme voices >= 5 AND sub-cluster count >= 2
        high_vol_urgent = [u for u in urgent if int(u.get("numerator") or 0) >= 5]
        self.assertTrue(all(isinstance(u.get("sub_issues"), list) for u in high_vol_urgent))
        low_vol_urgent = [u for u in urgent if int(u.get("numerator") or 0) < 5]
        self.assertTrue(all(len(u.get("sub_issues") or []) == 0 for u in low_vol_urgent))
        self.assertIn("competitor_gap_opportunities", ov)
        # Seeded competitors have high negative rate on pain themes -> competitor_gap_opportunities or counter-attack cards exist
        opps = [f for f in ov["findings"] if f["layer"] == "opportunity"]
        self.assertTrue(all(o.get("opportunity_type") in ("主图卖点放大", "竞品短板反击") for o in opps))

    def test_structured_query_filters(self) -> None:
        st, res = self._post(
            "/api/v1/workbench/query",
            {"product_id": "prod_ws_01", "country": "DE", "rating": 1, "limit": 50},
        )
        self.assertEqual(st, 200, res)
        self.assertGreater(res["total_matched"], 0)
        for q in res["quotes"]:
            self.assertEqual(q["country_code"], "DE")
            self.assertEqual(int(round(float(q["rating"]))), 1)
            self.assertIn("theme_name", q)
            self.assertIn("occurred_at", q)

    def test_backward_compatible_absa_in_predictor_and_serving(self) -> None:
        def absa_transport(url, headers, body, timeout_s):
            payload = {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "overall_sentiment": "neutral",
                                    "proxy_nps": "passive",
                                    "first_theme": "THM-PQ-01",
                                    "theme_ids": ["THM-PQ-01", "THM-UD-08"],
                                    "theme_confidences": {"THM-PQ-01": 0.91, "THM-UD-08": 0.88},
                                    "theme_sentiments": {"THM-PQ-01": "negative", "THM-UD-08": "positive"},
                                }
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 350, "completion_tokens": 80},
            }
            return 200, json.dumps(payload).encode("utf-8")

        predictor = OpenAICompatiblePredictor.from_env(
            "deepseek", env={"DEEPSEEK_API_KEY": "sk-absa-mock"}, transport=absa_transport
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            receipt = Path(tmpdir) / "absa_receipt.json"
            receipt.write_text(
                json.dumps(
                    {
                        "items": 246,
                        "coverage": 0.96,
                        "strict_closed_set": True,
                        "gold_sha256": "b" * 64,
                        "passed": True,
                        "prd_three_layer_gate": {"status": "passed", "passed": True},
                        "inter_annotator": {"n": 246, "total_items": 246, "missing_annotators": 0, "kappa": 0.78, "passed": True},
                        "tags": {"min_tag_support": 30, "tags_with_support": 5, "tags_passing_wilson": 5, "failed_tags": [], "passed": True},
                        "thresholds": {"min_tag_support": 30, "min_coverage": 0.90, "min_verified_themes": 4},
                        "adapter_stats": predictor.binding_fingerprint(),
                    }
                ),
                encoding="utf-8",
            )
            with self.db.transaction():
                self.db.execute(
                    """INSERT INTO voices(
                        voice_id, tenant_id, workspace_id, product_id, source_domain,
                        platform, site, country_code, source_lang, locale, occurred_at,
                        rating, is_own_product, is_vine, content_redacted, translated_zh,
                        translated_en, pii_redacted_at, pii_findings_count, dedup_hash
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        "v_absa_1", "tenant_ws", "ws_main", "prod_ws_01", "review",
                        "amazon", "amazon.com", "US", "en", "en-US", "2026-12-18T10:00:00Z",
                        3, 1, 0, "Very compact for travel, but charging port gets hot.",
                        "出差携带很轻便，但充电口会发烫。",
                        "Very compact for travel, but charging port gets hot.",
                        "2026-12-18T10:01:00Z", 0, "hash_v_absa_1",
                    ),
                )
            res = tag_workspace_voices(
                self.db,
                tenant_id="tenant_ws",
                workspace_id="ws_main",
                actor_id="user_owner",
                predictor=predictor,
                voice_ids=["v_absa_1"],
                approval_enabled=True,
                receipt_path=receipt,
            )
            self.assertEqual(res["labels_written"], 2)
            rows = self.db.fetch_all(
                "SELECT theme_id, sentiment FROM label_results WHERE voice_id = 'v_absa_1'"
            )
            by_tid = {r["theme_id"]: r["sentiment"] for r in rows}
            self.assertEqual(by_tid["THM-PQ-01"], "negative")
            self.assertEqual(by_tid["THM-UD-08"], "positive")


if __name__ == "__main__":
    unittest.main()
