"""Data-source connections, disconnect-and-delete cascade, and seller CSV uploads."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.api.server import VocApiRouter
from backend.core.db import Database
from backend.run_server import seed_demo_database

D10_CSV = (
    "order-id,return-date,sku,reason,customer-comments,buyer-email\n"
    "111-0001,2026-12-01,B0WS000001,DEFECTIVE,Lid leaks write me at jane.doe@example.com,jane.doe@example.com\n"
    "111-0002,2026-12-02,UNKNOWN-SKU,NOT_AS_DESCRIBED,Wrong size,\n"
    "111-0003,2026-12-03,B0WS000001,,No reason given,\n"
    "111-0004,2026-12-04,b0ws000001,NO_LONGER_NEEDED,,\n"
)


class ConnectionsAndUploadsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        seed_demo_database(self.db)
        sessions = {
            "admin": {"tenant_id": "tenant_ws", "workspace_id": "ws_main", "user_id": "user_owner", "role": "admin"},
            "viewer": {"tenant_id": "tenant_ws", "workspace_id": "ws_main", "user_id": "user_v", "role": "viewer"},
            "other": {"tenant_id": "tenant_other", "workspace_id": "ws_x", "user_id": "u", "role": "admin"},
        }
        self.router = VocApiRouter(self.db, sessions)

    def _req(self, method, path, body=None, who="admin"):
        return self.router.handle_request(method, path, headers={"Authorization": f"Bearer {who}"}, body=body)

    def _count(self, sql, params=()):
        return self.db.fetch_one(sql, params)["n"]

    def _platform(self, name):
        _, res = self._req("GET", "/api/v1/workbench/connections")
        return next(p for p in res["platforms"] if p["platform"] == name)

    def test_lists_real_connection_state(self) -> None:
        shop = self._platform("shopify")
        self.assertEqual(shop["state_cn"], "已连接")
        self.assertEqual(shop["owned_records"], 4)
        self.assertNotIn("warmsprout.myshopify", shop["connection"]["account_masked"])
        amazon = self._platform("amazon")
        self.assertEqual(amazon["state_cn"], "审批过渡期")
        self.assertGreater(amazon["public_reviews"], 0)
        self.assertIsNone(amazon["connection"])

    def test_disconnect_retaining_data(self) -> None:
        st, res = self._req("POST", "/api/v1/workbench/connections/conn_shopify/disconnect", {"delete_data": False})
        self.assertEqual(st, 200)
        self.assertEqual(res["purged_records"], 0)
        self.assertTrue(res["tokens_revoked"])
        self.assertEqual(self._count("SELECT COUNT(*) AS n FROM voices WHERE platform = 'shopify'"), 4)
        row = self.db.fetch_one("SELECT * FROM oauth_connections WHERE connection_id = 'conn_shopify'")
        self.assertEqual((row["status"], row["kms_token_ref"], row["disconnect_policy"]), ("disconnected", "revoked", "retain_redacted"))
        self.assertEqual(self._platform("shopify")["state_cn"], "已断开")

    def test_disconnect_deleting_data_only_touches_that_source(self) -> None:
        before_total = self._count("SELECT COUNT(*) AS n FROM voices")
        st, res = self._req("POST", "/api/v1/workbench/connections/conn_zendesk/disconnect", {"delete_data": True})
        self.assertEqual(st, 200)
        self.assertEqual(res["purged_records"], 4)
        self.assertEqual(self._count("SELECT COUNT(*) AS n FROM voices WHERE platform = 'zendesk'"), 0)
        self.assertEqual(self._count("SELECT COUNT(*) AS n FROM voices"), before_total - 4)
        self.assertEqual(self._count("SELECT COUNT(*) AS n FROM voices WHERE platform = 'shopify'"), 4)
        audit = self.db.fetch_one(
            "SELECT COUNT(*) AS n FROM audit_logs WHERE action = 'connection.disconnect' AND resource_id = 'conn_zendesk'"
        )
        self.assertEqual(audit["n"], 1)
        st, _ = self._req("POST", "/api/v1/workbench/connections/conn_zendesk/disconnect", {"delete_data": True})
        self.assertEqual(st, 409)

    def test_disconnect_guards(self) -> None:
        path = "/api/v1/workbench/connections/conn_shopify/disconnect"
        self.assertEqual(self._req("POST", path, {"delete_data": True}, who="viewer")[0], 403)
        self.assertEqual(self._req("POST", path, {"delete_data": "yes"})[0], 400)
        self.assertEqual(self._req("POST", path, {})[0], 400)
        self.assertEqual(self._req("POST", "/api/v1/workbench/connections/nope/disconnect", {"delete_data": True})[0], 404)
        self.assertEqual(self._req("POST", path, {"delete_data": True}, who="other")[0], 404)
        self.assertEqual(self._count("SELECT COUNT(*) AS n FROM voices WHERE platform = 'shopify'"), 4)

    def test_amazon_return_upload_strips_pii_and_can_be_withdrawn(self) -> None:
        before = self._count("SELECT COUNT(*) AS n FROM voices")
        owned_before = self._platform("amazon")["owned_records"]
        st, res = self._req(
            "POST", "/api/v1/workbench/uploads", {"dataset_code": "D10", "filename": "returns.csv", "csv_text": D10_CSV}
        )
        self.assertEqual(st, 201)
        self.assertEqual(res["accepted_rows"], 2)
        self.assertEqual(res["rejected_rows"], 2)
        self.assertEqual(res["stripped_columns"], ["buyer-email"])
        codes = sorted(e["code"] for e in res["row_errors"])
        self.assertEqual(codes, ["REQUIRED_FIELD_EMPTY", "SKU_NOT_MONITORED"])
        rows = self.db.fetch_all("SELECT * FROM voices WHERE voice_id LIKE ?", (res["upload_id"] + "%",))
        self.assertEqual(len(rows), 2)
        self.assertTrue(all("@" not in r["content_redacted"] for r in rows))
        self.assertTrue(all(r["source_domain"] == "return" for r in rows))
        self.assertEqual(self._platform("amazon")["owned_records"], owned_before + 2)

        st, listed = self._req("GET", "/api/v1/workbench/uploads")
        self.assertEqual(listed["uploads"][0]["accepted_rows"], 2)

        st, wd = self._req("POST", f"/api/v1/workbench/uploads/{res['upload_id']}/withdraw")
        self.assertEqual((st, wd["removed_rows"]), (200, 2))
        self.assertEqual(self._count("SELECT COUNT(*) AS n FROM voices"), before)
        self.assertEqual(self._req("POST", f"/api/v1/workbench/uploads/{res['upload_id']}/withdraw")[0], 409)

    def test_seller_table_upload_and_validation(self) -> None:
        csv_text = "batch_id,sku,production_date,factory_name,quantity\nB1,B0WS000001,2026-10-01,Plant A,500\nB2,B0WS000001,2026-10-02,Plant A,-3\n"
        st, res = self._req("POST", "/api/v1/workbench/uploads", {"dataset_code": "D27", "csv_text": csv_text})
        self.assertEqual((st, res["accepted_rows"], res["rejected_rows"]), (201, 1, 1))
        self.assertEqual(self._count("SELECT COUNT(*) AS n FROM seller_table_rows WHERE upload_id = ?", (res["upload_id"],)), 1)

        st, res = self._req("POST", "/api/v1/workbench/uploads", {"dataset_code": "D27", "csv_text": "sku\nX\n"})
        self.assertEqual(st, 400)
        self.assertIn("batch_id", res["missing_columns"])
        self.assertEqual(self._req("POST", "/api/v1/workbench/uploads", {"dataset_code": "D99", "csv_text": "a\n"})[0], 400)
        big = "batch_id,sku,production_date,factory_name,quantity\n" + "x" * (2 * 1024 * 1024)
        self.assertEqual(self._req("POST", "/api/v1/workbench/uploads", {"dataset_code": "D27", "csv_text": big})[0], 413)
        self.assertEqual(
            self._req("POST", "/api/v1/workbench/uploads", {"dataset_code": "D27", "csv_text": csv_text}, who="viewer")[0], 403
        )


if __name__ == "__main__":
    unittest.main()
