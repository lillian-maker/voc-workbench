"""D11 cross-page numeric consistency: the same number must read the same on every page, report and capability."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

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

        # Overview total vs connection page: every voice belongs to exactly one source row
        self.assertEqual(
            ov["total_voices"], sum(p["owned_records"] + p["public_reviews"] for p in conns["platforms"])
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


if __name__ == "__main__":
    unittest.main()
