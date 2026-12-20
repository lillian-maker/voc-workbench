"""D11 cross-page numeric consistency: the same number must read the same on every page, report and capability."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.analytics.sound_base import wilson_ci
from backend.api.server import VocApiRouter
from backend.core.db import Database
from backend.reports.engine import format_nps
from backend.run_server import seed_demo_database


class CrossPageConsistencyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        seed_demo_database(self.db)
        self.router = VocApiRouter(
            self.db, {"t": {"tenant_id": "tenant_ws", "workspace_id": "ws_main", "user_id": "user_owner", "role": "admin"}}
        )

    def _get(self, path):
        st, res = self.router.handle_request("GET", path, headers={"Authorization": "Bearer t"})
        self.assertEqual(st, 200, path)
        return res

    def _post(self, path, body=None):
        return self.router.handle_request("POST", path, headers={"Authorization": "Bearer t"}, body=body or {})

    def _cap(self, name, body=None):
        st, res = self._post(f"/api/v1/capabilities/{name}", body)
        self.assertEqual(st, 200, name)
        return res

    def _all_products(self):
        view = self._get("/api/v1/workbench/products")
        return view, view["own_products"] + view["competitor_products"]

    def assert_consistent(self) -> None:
        ov = self._get("/api/v1/workbench/overview")
        view, products = self._all_products()
        conns = self._get("/api/v1/workbench/connections")
        actions = self._get("/api/v1/workbench/actions")
        reports = self._get("/api/v1/workbench/reports")

        # Overview headline counts vs product page
        self.assertEqual(ov["monitored_products_count"], len(products))
        self.assertEqual(ov["own_products_count"], len(view["own_products"]))
        self.assertEqual(ov["competitor_products_count"], len(view["competitor_products"]))
        self.assertEqual(ov["negative_voices"], sum(p["negative_count"] for p in products))

        # Overview own total vs connection page: Connections counts ONLY own-product voices (never competitor reviews)
        self.assertEqual(
            ov["own_voices_count"], sum(p["owned_records"] + p["public_reviews"] for p in conns["platforms"])
        )

        # Open actions: overview vs effect review vs product page
        open_actions = [a for a in actions["actions"] if a["status"] != "closed"]
        self.assertEqual(ov["open_action_items"], len(open_actions))
        self.assertEqual(ov["open_action_items"], sum(p["open_actions"] for p in products))

        # Published reports: overview vs report centre
        published = [r for r in reports["reports"] if r.get("publish_status", "published") == "published"]
        self.assertEqual(ov["published_reports"], len(published))

        # Capability mirrors the REST overview
        cap_ov = self._cap("voc.get_overview")
        for key in ("total_voices", "negative_voices", "monitored_products_count", "open_action_items", "published_reports"):
            self.assertEqual(cap_ov[key], ov[key], key)

        compare = {p["product_id"]: p for p in self._cap("voc.compare_competitors")["products"]}
        for p in products:
            detail = self._get(f"/api/v1/workbench/products/{p['product_id']}")
            # List row and detail header are the same object
            for key in ("samples", "avg_rating", "negative_count", "negative_rate_pct", "health_score", "nps_estimate"):
                self.assertEqual(detail["product"][key], p[key], (p["product_id"], key))
            if p["nps_estimate"] is not None:
                self.assertEqual(detail["nps"]["estimate"], p["nps_estimate"])
                self.assertEqual(detail["nps"]["samples"], p["samples"])
            self.assertEqual(sum(int(v) for v in detail["rating_distribution"].values()), p["samples"])

            health = self._cap("voc.get_product_health", {"product_id": p["product_id"]})
            self.assertEqual(health["health_score"], p["health_score"], p["product_id"])
            nps = self._cap("voc.get_nps_report", {"product_id": p["product_id"]})
            self.assertEqual(nps["calibrated_nps"], p["nps_estimate"], p["product_id"])

            if p["product_id"] in compare:
                row = compare[p["product_id"]]
                self.assertAlmostEqual(row["negative_rate"] * 100, p["negative_rate_pct"], places=1)
                self.assertAlmostEqual(row["avg_rating"], p["avg_rating"], places=1)

        # Monthly NPS report headline equals the own product's NPS on the product page
        own = view["own_products"][0]
        st, rep = self._post("/api/v1/workbench/reports/generate", {"template_code": 3})
        self.assertEqual(st, 200)
        findings = rep["body"]["sections"]["关键发现与数据口径"]["findings"]
        self.assertEqual(findings[0]["calibrated_nps"], own["nps_estimate"])
        self.assertIn(f"推荐意愿估算为 {format_nps(own['nps_estimate'])}", rep["body"]["sections"]["结论摘要"]["summary"])
        self.assertEqual(findings[0]["five_tuple"]["object_id"], own["product_id"])

        # D16: Overview findings match /findings endpoint, product detail theme stats, and voc.query_voices
        findings_ep = self._get("/api/v1/workbench/findings")
        self.assertEqual(ov["findings"], findings_ep["findings"])
        self.assertEqual(ov["primary_product_id"], own["product_id"])
        self.assertGreater(len(ov["findings"]), 0)
        urgent = [f for f in ov["findings"] if f["layer"] == "urgent"]
        if any(f["is_safety"] for f in urgent):
            self.assertTrue(urgent[0]["is_safety"], "Safety finding must always be pinned first")
        for card in ov["findings"]:
            detail = self._get(f"/api/v1/workbench/products/{card['product_id']}")
            theme_map = {t["theme_id"]: t for t in detail["themes"]}
            self.assertIn(card["theme_id"], theme_map)
            trow = theme_map[card["theme_id"]]
            expected_num = trow["negative_count"] if card["layer"] == "urgent" else trow["positive_count"]
            expected_den = sum(t["samples"] for t in detail["themes"])
            self.assertEqual(card["numerator"], expected_num, card["finding_id"])
            self.assertEqual(card["denominator"], expected_den, card["finding_id"])
            if not card["insufficient_sample"]:
                rate, lo, hi = wilson_ci(expected_num, expected_den)
                self.assertEqual(card["rate_pct"], round(rate * 100.0, 2))
                self.assertEqual(card["ci_pct"], [round(lo * 100.0, 2), round(hi * 100.0, 2)])
            else:
                self.assertIsNone(card["rate_pct"])
                self.assertIsNone(card["ci_pct"])

            sent = "negative" if card["layer"] == "urgent" else "positive"
            qres = self._cap(
                "voc.query_voices",
                {"product_id": card["product_id"], "theme_id": card["theme_id"], "sentiment": sent, "limit": 50},
            )
            self.assertEqual(qres["total_matched"], card["numerator"], card["finding_id"])
            queried_ids = {q["voice_id"] for q in qres["quotes"]}
            for quote in card["quotes"]:
                self.assertIn(quote["voice_id"], queried_ids, card["finding_id"])
            # G1 + PRD v1.2 Item 4: P0 safety cards exempt counter-positive quotes; regular cards always provide them
            self.assertEqual(len(card["weekly_trend"]), 12, card["finding_id"])
            if card.get("counter_quotes_exempt"):
                self.assertEqual(len(card["counter_quotes"]), 0, card["finding_id"])
            else:
                self.assertGreater(len(card["counter_quotes"]), 0, card["finding_id"])
            self.assertGreater(len(card["source_breakdown"]), 0, card["finding_id"])
            self.assertIn(card["workflow_step"], (1, 2, 3, 4))

        # G1: effect review returns live weekly attribution series for ready workspace
        self.assertTrue(actions["attribution"]["has_live_series"])
        self.assertEqual(len(actions["attribution"]["series"]), 7)

    def test_seeded_workspace_is_consistent(self) -> None:
        self.assert_consistent()

    def test_still_consistent_after_handoff(self) -> None:
        st, _ = self._post(
            "/api/v1/workbench/actions/handoff",
            {"product_id": "prod_ws_01", "title": "密封圈改良", "severity": "P0", "item_type": "risk"},
        )
        self.assertEqual(st, 201)
        self.assert_consistent()
        own = self._all_products()[1][0]
        self.assertEqual(own["open_actions"], 1)
        self.assertEqual(own["safety_alerts"], 1)

    def test_still_consistent_after_disconnect_and_upload(self) -> None:
        before = self._get("/api/v1/workbench/overview")["total_voices"]
        st, res = self._post("/api/v1/workbench/connections/conn_zendesk/disconnect", {"delete_data": True})
        self.assertEqual(st, 200)
        self.assertEqual(self._get("/api/v1/workbench/overview")["total_voices"], before - res["purged_records"])
        st, up = self._post(
            "/api/v1/workbench/uploads",
            {
                "dataset_code": "D10",
                "filename": "r.csv",
                "csv_text": "order-id,return-date,sku,reason,customer-comments\n1,2026-12-01,B0WS000001,DEFECTIVE,Lid leaks\n",
            },
        )
        self.assertEqual(st, 201)
        self.assert_consistent()
        st, _ = self._post(f"/api/v1/workbench/uploads/{up['upload_id']}/withdraw")
        self.assertEqual(st, 200)
        self.assert_consistent()

    def test_d16_insufficient_sample_rule_exclusion_and_safety_keyword_pinning(self) -> None:
        with self.db.transaction():
            self.db.execute(
                "INSERT INTO tenants(tenant_id, workspace_id, name, subscription_tier) VALUES (?,?,?,?)",
                ("tenant_sm", "ws_sm", "SmallShop", "starter"),
            )
            self.db.execute(
                """INSERT INTO monitored_products(
                    product_id, tenant_id, workspace_id, slot_index, is_own_product,
                    platform, site, country_code, external_sku_or_asin, title, category
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                ("prod_sm_01", "tenant_sm", "ws_sm", 0, 1, "amazon", "amazon.com", "US", "B0SM000001", "迷你温奶杯", "母婴"),
            )
            # 3 normal negative voices on core P2 THM-PQ-09, 1 voice with D20 safety keyword "smoke" on P2 THM-PQ-08,
            # plus rule-fallback and uncountable labels that MUST NOT be counted.
            rows = [
                ("v_sm_1", "THM-PQ-09", "negative", "model", 1, "Plastic feels thin.", "塑料感很强。", 2),
                ("v_sm_2", "THM-PQ-09", "negative", "model", 1, "Cheap material.", "材质偏廉价。", 2),
                ("v_sm_3", "THM-PQ-09", "negative", "model", 1, "Flimsy lid.", "盖子偏薄。", 2),
                ("v_sm_4", "THM-PQ-08", "negative", "model", 1, "Smoke came out of base.", "底座冒烟了。", 1),
                ("v_sm_rule", "THM-PQ-09", "negative", "rule", 0, "Rule fallback item.", "规则兜底项。", 1),
                ("v_sm_uncount", "THM-PQ-09", "negative", "model", 0, "Uncountable item.", "不可计数项。", 1),
            ]
            for vid, tid, sent, method, countable, raw, zh, rating in rows:
                self.db.execute(
                    """INSERT INTO voices(
                        voice_id, tenant_id, workspace_id, product_id, source_domain,
                        platform, site, country_code, source_lang, locale, occurred_at,
                        rating, is_own_product, is_vine, content_redacted, translated_zh,
                        translated_en, pii_redacted_at, pii_findings_count, dedup_hash
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        vid, "tenant_sm", "ws_sm", "prod_sm_01", "review",
                        "amazon", "amazon.com", "US", "en", "en-US", "2026-12-10T09:00:00Z",
                        rating, 1, 0, raw, zh, raw, "2026-12-10T09:01:00Z", 0, f"h_{vid}",
                    ),
                )
                self.db.execute(
                    """INSERT INTO label_results(
                        label_id, tenant_id, workspace_id, voice_id, theme_id,
                        sentiment, intensity, intent, persona, confidence,
                        label_method, is_countable, model_version, api_route
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        f"l_{vid}", "tenant_sm", "ws_sm", vid, tid,
                        sent, 4, "defect", "parent", 0.9, method, countable, "v7.5.1", "API1",
                    ),
                )
        router = VocApiRouter(
            self.db,
            {"sm": {"tenant_id": "tenant_sm", "workspace_id": "ws_sm", "user_id": "u_sm", "role": "admin"}},
        )
        st, ov = router.handle_request("GET", "/api/v1/workbench/overview", headers={"Authorization": "Bearer sm"})
        self.assertEqual(st, 200)
        findings = ov["findings"]
        self.assertEqual(len(findings), 2)
        # Rule-fallback and is_countable=0 labels excluded -> denominator is exactly 4
        self.assertEqual(findings[0]["denominator"], 4)
        self.assertTrue(findings[0]["insufficient_sample"])
        self.assertIsNone(findings[0]["rate_pct"])
        self.assertIsNone(findings[0]["ci_pct"])
        # D20 safety keyword "smoke/冒烟" promotes P2 THM-PQ-08 to P0 safety at index 0 ahead of larger volume THM-PQ-09
        self.assertEqual(findings[0]["theme_id"], "THM-PQ-08")
        self.assertTrue(findings[0]["is_safety"])
        self.assertEqual(findings[0]["priority"], "P0")
        self.assertEqual(findings[0]["numerator"], 1)
        self.assertEqual(findings[1]["theme_id"], "THM-PQ-09")
        self.assertEqual(findings[1]["numerator"], 3)


if __name__ == "__main__":
    unittest.main()
