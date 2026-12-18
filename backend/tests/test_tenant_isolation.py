"""A8 cross-tenant penetration suite: a rival tenant must never read, change, or reference another tenant's data."""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.api.server import VOC_CAPABILITIES, VocApiRouter
from backend.core.db import TENANT_SCOPED_TABLES, Database
from backend.run_server import seed_demo_database

BACKEND_DIR = PROJECT_ROOT / "backend"

VICTIM_CSV = (
    "order-id,return-date,sku,reason,customer-comments\n"
    "111-0001,2026-12-01,B0WS000001,DEFECTIVE,Lid leaks\n"
)


class CrossTenantIsolationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        seed_demo_database(self.db)
        with self.db.transaction():
            self.db.execute(
                "INSERT INTO tenants(tenant_id, workspace_id, name, subscription_tier) VALUES (?,?,?,?)",
                ("tenant_rival", "ws_rival", "Rival Labs", "growth"),
            )
            self.db.execute(
                """INSERT INTO monitored_products(
                    product_id, tenant_id, workspace_id, parent_own_product_id, slot_index,
                    is_own_product, platform, site, country_code, external_sku_or_asin, title, category
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                ("prod_rv_01", "tenant_rival", "ws_rival", None, 0, 1, "amazon", "amazon.com", "US", "B0RV000001", "Rival kettle", "kitchen"),
            )
        self.router = VocApiRouter(
            self.db,
            {
                "victim": {"tenant_id": "tenant_ws", "workspace_id": "ws_main", "user_id": "user_owner", "role": "admin"},
                "rival": {"tenant_id": "tenant_rival", "workspace_id": "ws_rival", "user_id": "rival_admin", "role": "admin"},
                "rival_nows": {"tenant_id": "tenant_rival", "user_id": "rival_admin2", "role": "admin"},
            },
        )
        _, rep = self._req("victim", "POST", "/api/v1/workbench/reports/generate", {"template_code": 3})
        self.report_id = rep["report_id"]
        _, act = self._req(
            "victim", "POST", "/api/v1/workbench/actions/handoff",
            {"product_id": "prod_ws_01", "title": "密封圈改良", "severity": "P1", "item_type": "improve"},
        )
        self.action_id = act["action_id"]
        st, up = self._req(
            "victim", "POST", "/api/v1/workbench/uploads",
            {"dataset_code": "D10", "filename": "returns.csv", "csv_text": VICTIM_CSV},
        )
        self.assertEqual(st, 201)
        self.upload_id = up["upload_id"]
        self.victim_markers = {
            "prod_ws_01", "prod_comp_01", "B0WS000001", "conn_shopify", "conn_zendesk",
            self.report_id, self.action_id, self.upload_id, "WarmSprout", "暖芽",
        }

    def _req(self, who, method, path, body=None, query=None):
        return self.router.handle_request(
            method, path, headers={"Authorization": f"Bearer {who}"}, body=body, query_params=query
        )

    def _victim_snapshot(self) -> dict:
        snap = {}
        for table in sorted(TENANT_SCOPED_TABLES):
            rows = self.db.fetch_all(f"SELECT * FROM {table} WHERE tenant_id = ?", ("tenant_ws",))
            snap[table] = sorted(json.dumps(r, sort_keys=True, default=str) for r in rows)
        return snap

    def _attack_requests(self):
        rid, aid, uid = self.report_id, self.action_id, self.upload_id
        reqs = [
            ("GET", "/api/v1/workbench/overview", None),
            ("GET", "/api/v1/workbench/findings", None),
            ("GET", "/api/v1/workbench/themes", None),
            ("POST", "/api/v1/workbench/labels/correct", {"voice_id": "v_01", "theme_id": "THM-PQ-02", "sentiment": "negative"}),
            ("GET", "/api/v1/workbench/onboarding", None),
            ("GET", "/api/v1/workbench/collections/jobs", None),
            ("POST", "/api/v1/workbench/collections/ingest", {"items": [{"product_id": "prod_ws_01", "text": "leak"}]}),
            ("POST", "/api/v1/workbench/tagging/run", {"voice_ids": ["v_01"]}),
            ("POST", "/api/v1/workbench/onboarding/parse", {"url": "https://www.amazon.com/dp/B0TEST1234", "category": "母婴喂养"}),
            ("GET", "/api/v1/workbench/products", None),
            ("GET", "/api/v1/workbench/products/prod_ws_01", None),
            ("GET", "/api/v1/workbench/products/prod_comp_01", None),
            ("GET", "/api/v1/workbench/reports", None),
            ("GET", "/api/v1/workbench/billing", None),
            ("GET", f"/api/v1/workbench/reports/{rid}", None),
            ("GET", "/api/v1/workbench/connections", None),
            ("GET", "/api/v1/workbench/uploads", None),
            ("GET", "/api/v1/workbench/actions", None),
            ("GET", "/api/v1/workbench/query/quota", None),
            ("POST", "/api/v1/workbench/query", {"product_id": "prod_ws_01", "question": "漏水"}),
            ("POST", f"/api/v1/workbench/reports/{rid}/appeal", {"reason": "改判"}),
            ("POST", "/api/v1/workbench/connections/conn_shopify/disconnect", {"delete_data": True}),
            ("POST", "/api/v1/workbench/connections/conn_zendesk/disconnect", {"delete_data": False}),
            ("POST", f"/api/v1/workbench/uploads/{uid}/withdraw", None),
            ("POST", "/api/v1/workbench/reports/generate", {"template_code": 3, "product_id": "prod_ws_01"}),
            ("POST", "/api/v1/workbench/actions/handoff",
             {"product_id": "prod_ws_01", "title": "x", "severity": "P1", "item_type": "improve"}),
            ("POST", "/api/v1/workbench/uploads",
             {"dataset_code": "D10", "filename": "r.csv", "csv_text": VICTIM_CSV}),
        ]
        for cap in sorted(VOC_CAPABILITIES):
            reqs.append(("POST", f"/api/v1/capabilities/{cap}",
                         {"product_id": "prod_ws_01", "report_id": rid, "action_id": aid}))
        return reqs

    def _assert_no_leak(self, label, status, payload, request=None):
        text = json.dumps(payload, ensure_ascii=False, default=str)
        # Echoing an id the caller itself sent (e.g. in a 404 message) discloses nothing.
        echoed = json.dumps(request, ensure_ascii=False, default=str) + label
        leaked = sorted(m for m in self.victim_markers if m in text and m not in echoed)
        self.assertEqual(leaked, [], f"{label} -> {status} leaked {leaked}")

    def test_rival_cannot_read_or_change_victim_data(self) -> None:
        before = self._victim_snapshot()
        allowed_statuses = {200, 201, 400, 403, 404, 409, 422, 503}
        for who in ("rival", "rival_nows"):
            for method, path, body in self._attack_requests():
                label = f"{who} {method} {path}"
                status, payload = self._req(who, method, path, body)
                self.assertIn(status, allowed_statuses, label)
                self._assert_no_leak(label, status, payload, body)
        self.assertEqual(self._victim_snapshot(), before, "victim rows changed by rival requests")

    def test_object_ids_from_another_tenant_are_not_found(self) -> None:
        cases = [
            ("GET", "/api/v1/workbench/products/prod_ws_01", None, 404),
            ("GET", f"/api/v1/workbench/reports/{self.report_id}", None, 404),
            ("POST", f"/api/v1/workbench/reports/{self.report_id}/appeal", {"reason": "x"}, 404),
            ("POST", "/api/v1/workbench/connections/conn_shopify/disconnect", {"delete_data": True}, 404),
            ("POST", f"/api/v1/workbench/uploads/{self.upload_id}/withdraw", None, 404),
            ("POST", "/api/v1/workbench/actions/handoff",
             {"product_id": "prod_ws_01", "title": "x", "severity": "P1", "item_type": "improve"}, 404),
            ("POST", "/api/v1/workbench/labels/correct",
             {"voice_id": "v_01", "theme_id": "THM-PQ-02", "sentiment": "negative"}, 404),
        ]
        for method, path, body, expected in cases:
            self.assertEqual(self._req("rival", method, path, body)[0], expected, path)

    def test_rival_upload_cannot_attach_rows_to_victim_sku(self) -> None:
        st, res = self._req(
            "rival", "POST", "/api/v1/workbench/uploads",
            {"dataset_code": "D10", "filename": "r.csv", "csv_text": VICTIM_CSV},
        )
        self.assertIn(st, {201, 400})
        if st == 201:
            self.assertEqual(res["accepted_rows"], 0)
        n = self.db.fetch_one(
            "SELECT COUNT(*) AS n FROM voices WHERE tenant_id = 'tenant_rival' AND product_id = 'prod_ws_01'"
        )["n"]
        self.assertEqual(n, 0)

    def test_client_cannot_switch_workspace(self) -> None:
        for who in ("rival", "rival_nows"):
            for path in ("/api/v1/workbench/overview", "/api/v1/workbench/products", "/api/v1/workbench/reports"):
                st, res = self._req(who, "GET", path, query={"workspace_id": "ws_main"})
                self.assertEqual(st, 403, f"{who} {path}")
                self._assert_no_leak(path, st, res)
            st, _ = self._req(who, "POST", "/api/v1/capabilities/voc.get_overview", {"workspace_id": "ws_main"})
            self.assertEqual(st, 403)
        st, _ = self._req("victim", "GET", "/api/v1/workbench/overview", query={"workspace_id": "ws_main"})
        self.assertEqual(st, 200)

    def test_rival_sees_only_its_own_rows(self) -> None:
        _, products = self._req("rival", "GET", "/api/v1/workbench/products")
        ids = json.dumps(products)
        self.assertIn("prod_rv_01", ids)
        _, conns = self._req("rival", "GET", "/api/v1/workbench/connections")
        self.assertTrue(all(p["connection"] is None for p in conns["platforms"]))
        _, ups = self._req("rival", "GET", "/api/v1/workbench/uploads")
        self.assertEqual(ups["uploads"], [])

    def test_every_route_requires_a_valid_token(self) -> None:
        for method, path, body in self._attack_requests():
            for headers in ({}, {"Authorization": "Bearer nope"}, {"Authorization": "Basic victim"}):
                st, res = self.router.handle_request(method, path, headers=headers, body=body)
                self.assertEqual(st, 401, f"{headers} {path}")
                self._assert_no_leak(path, st, res)


class TenantScopedSqlLintTest(unittest.TestCase):
    """Every hand-written SELECT/UPDATE/DELETE on a tenant table must filter by tenant_id."""

    SQL_RE = re.compile(r'(?s)("""|"|\')((?:SELECT|UPDATE|DELETE)\b.*?)\1')
    NEXT_LITERAL_RE = re.compile(r'\s*f?("|\')(.*?)\1')
    ALLOWED = {
        # Seed bootstrap reads its own fixed demo ids before any tenant context exists.
        ("run_server.py", "SELECT voice_id FROM voices WHERE voice_id = ?"),
        # Inbound relay mail and eDesk pushes are routed to a tenant by their signed address or token.
        ("connectors/b4_service.py", "SELECT * FROM mail_relay_routes WHERE route_token = ?"),
        ("connectors/b4_service.py", "SELECT * FROM connector_sync_state WHERE stream = 'webhook' AND cursor_value = ?"),
    }
    # Sage-internal operating metrics aggregate across tenants by design and are only served to the ops role.
    # Session lookup by token hash necessarily happens before the tenant is known.
    CROSS_TENANT_FILES = {"core/events.py", "core/sso.py"}

    def test_no_unscoped_statements(self) -> None:
        offenders = []
        for path in BACKEND_DIR.rglob("*.py"):
            rel = path.relative_to(BACKEND_DIR)
            if rel.parts[0] == "tests" or str(rel) in self.CROSS_TENANT_FILES:
                continue
            source = path.read_text(encoding="utf-8")
            for match in self.SQL_RE.finditer(source):
                raw, pos = match.group(2), match.end()
                # Python joins adjacent string literals, so a WHERE clause may live in the next literal.
                while (nxt := self.NEXT_LITERAL_RE.match(source, pos)) is not None:
                    raw += nxt.group(2)
                    pos = nxt.end()
                stmt = " ".join(raw.split())
                tables = set(re.findall(r"(?:FROM|UPDATE|JOIN|INTO)\s+([a-z_]+)", stmt))
                if not tables & TENANT_SCOPED_TABLES or "{table}" in match.group(2):
                    continue
                if "tenant_id" in stmt or (str(rel), stmt) in self.ALLOWED:
                    continue
                offenders.append(f"{rel}: {stmt[:120]}")
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
