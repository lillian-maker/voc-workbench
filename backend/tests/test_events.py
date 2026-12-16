"""E7 core event tracking: whitelisted PRD 11.2 events, no PII, server-truth emission, internal metrics."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.api.server import VocApiRouter
from backend.core.db import Database
from backend.core.events import CLIENT_EVENTS, EVENT_SCHEMA, sanitize_props
from backend.run_server import seed_demo_database


class EventTrackingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        seed_demo_database(self.db)
        base = {"tenant_id": "tenant_ws", "workspace_id": "ws_main"}
        self.router = VocApiRouter(
            self.db,
            {
                "admin": {**base, "user_id": "user_owner", "role": "admin"},
                "viewer": {**base, "user_id": "user_v", "role": "viewer"},
                "ops": {**base, "user_id": "ops_1", "role": "internal_ops"},
            },
        )

    def _req(self, method, path, body=None, who="admin"):
        return self.router.handle_request(method, path, headers={"Authorization": f"Bearer {who}"}, body=body)

    def _events(self, name=None):
        rows = self.db.fetch_all(
            "SELECT * FROM product_events WHERE tenant_id = 'tenant_ws' ORDER BY occurred_at, event_id"
        )
        rows = [dict(r, props=json.loads(r["props_json"])) for r in rows]
        return [r for r in rows if name is None or r["event_name"] == name]

    def test_schema_covers_all_prd_events(self) -> None:
        self.assertEqual(len(EVENT_SCHEMA), 14)
        self.assertEqual(
            CLIENT_EVENTS,
            {"wb_onboard_submit", "wb_onboard_first_paint", "wb_home_view", "wb_lens_switch",
             "wb_evidence_drawer_open", "wb_label_feedback"},
        )

    def test_client_event_is_whitelisted_and_pii_free(self) -> None:
        st, res = self._req("POST", "/api/v1/workbench/events", {
            "event_name": "wb_evidence_drawer_open",
            "props": {
                "source_page": "jane.doe@example.com",
                "metric_name": "negative_rate",
                "evidence_count": "7",
                "is_translated": 1,
                "tenant_id": "tenant_other",
                "free_text": "call me at +1 415 555 0101",
            },
        })
        self.assertEqual((st, res["accepted"]), (202, True))
        ev = self._events("wb_evidence_drawer_open")[0]
        self.assertEqual(ev["props"], {"metric_name": "negative_rate", "evidence_count": 7, "is_translated": True})
        self.assertEqual((ev["tenant_id"], ev["user_role"], ev["origin"]), ("tenant_ws", "admin", "client"))
        self.assertNotIn("example.com", ev["props_json"])

    def test_client_cannot_forge_server_events(self) -> None:
        for name in ("wb_handoff_to_app", "wb_report_delivered", "unknown_event", ""):
            st, _ = self._req("POST", "/api/v1/workbench/events", {"event_name": name, "props": {}})
            self.assertEqual(st, 400, name)
        self.assertEqual(self._events(), [])

    def test_unauthenticated_event_rejected(self) -> None:
        st, _ = self.router.handle_request("POST", "/api/v1/workbench/events", headers={}, body={"event_name": "wb_home_view"})
        self.assertEqual(st, 401)

    def test_server_events_follow_real_outcomes(self) -> None:
        self._req("POST", "/api/v1/workbench/query", {"product_id": "prod_ws_01"})
        q = self._events("wb_query_execute")[0]["props"]
        self.assertEqual((q["query_type"], q["daily_quota_used"], q["hit_quota_limit"]), ("data", 1, False))
        self.assertGreaterEqual(q["latency_ms"], 0)

        st, rep = self._req("POST", "/api/v1/workbench/reports/generate", {"template_code": 3, "tier": "深度"})
        self.assertEqual(st, 200)
        plan = self._events("wb_report_plan_confirm")[0]["props"]
        self.assertEqual((plan["template_code"], plan["tier"]), (3, "deep"))
        done = self._events("wb_report_delivered")[0]["props"]
        self.assertEqual((done["report_id"], done["qa_passed"]), (rep["report_id"], True))

        self.assertEqual(self._req("POST", "/api/v1/workbench/reports/generate", {"template_code": 9})[0], 400)
        self.assertEqual(len(self._events("wb_report_plan_confirm")), 1)

        st, _ = self._req("POST", f"/api/v1/workbench/reports/{rep['report_id']}/appeal", {"reason": "旧批次应剔除"})
        self.assertEqual(st, 201)
        self.assertEqual(self._events("wb_report_appeal")[0]["props"]["report_id"], rep["report_id"])

        st, act = self._req("POST", "/api/v1/workbench/actions/handoff", {
            "product_id": "prod_ws_01", "title": "密封圈改良", "severity": "P1", "item_type": "risk",
            "target_experts": ["品质专家"], "has_confirmed_cause": True,
        })
        self.assertEqual(st, 201)
        h = self._events("wb_handoff_to_app")[0]["props"]
        self.assertEqual(h, {"discovery_type": "risk", "item_count": 1, "target_experts": ["品质专家"], "has_confirmed_cause": True})

        self._req("POST", "/api/v1/workbench/connections/conn_zendesk/disconnect", {"delete_data": True})
        self.assertEqual(self._events("wb_connector_oauth")[0]["props"], {"platform": "zendesk", "action": "disconnect"})
        self.assertEqual(self._req("POST", "/api/v1/workbench/connections/conn_zendesk/disconnect", {"delete_data": True})[0], 409)
        self.assertEqual(len(self._events("wb_connector_oauth")), 1)

    def test_quota_hit_is_tracked(self) -> None:
        self.db.execute(
            "INSERT INTO query_quota_daily(quota_id, tenant_id, workspace_id, quota_date, query_count, daily_limit) "
            "VALUES ('q1', 'tenant_ws', 'ws_main', date('now'), 100, 100)"
        )
        st, _ = self._req("POST", "/api/v1/workbench/query", {})
        self.assertEqual(st, 429)
        ev = self._events("wb_query_execute")[0]["props"]
        self.assertEqual((ev["hit_quota_limit"], ev["daily_quota_used"]), (True, 100))

    def test_app_status_and_retest_callbacks(self) -> None:
        _, act = self._req("POST", "/api/v1/workbench/actions/handoff", {
            "product_id": "prod_ws_01", "title": "密封圈改良", "severity": "P0", "item_type": "risk",
        })
        aid = act["action_id"]
        base = f"/api/v1/workbench/actions/{aid}"
        self.assertEqual(self._req("POST", base + "/status", {"app_status": "launched"}, who="viewer")[0], 403)
        self.assertEqual(self._req("POST", "/api/v1/workbench/actions/nope/status", {"app_status": "launched"})[0], 404)
        self.assertEqual(self._req("POST", base + "/status", {})[0], 400)
        st, res = self._req("POST", base + "/status", {"app_status": "launched", "launched_at": "2026-12-01T00:00:00Z"})
        self.assertEqual((st, res["status"]), (200, "launched_waiting"))
        self.assertEqual(self._req("POST", base + "/retest", {"current_rate": 2, "baseline_rate": 0.3})[0], 400)
        st, res = self._req("POST", base + "/retest", {"current_rate": 0.28, "baseline_rate": 0.30, "eval_method": "did"})
        self.assertEqual((st, res["status"], res["is_relapsed"]), (200, "relapsed", True))
        ev = self._events("wb_retest_result")[0]["props"]
        self.assertEqual(ev, {"action_id": aid, "eval_method": "did", "verdict": "relapsed", "is_relapsed": True})
        _, actions = self._req("GET", "/api/v1/workbench/actions")
        row = next(a for a in actions["actions"] if a["action_id"] == aid)
        self.assertEqual(row["status"], "relapsed")

    def test_internal_metrics_only_for_ops(self) -> None:
        self.assertEqual(self._req("GET", "/api/v1/internal/metrics")[0], 403)
        _, act = self._req("POST", "/api/v1/workbench/actions/handoff", {
            "product_id": "prod_ws_01", "title": "x", "severity": "P2", "item_type": "improve",
        })
        self._req("POST", f"/api/v1/workbench/actions/{act['action_id']}/status", {"app_status": "launched"})
        self._req("POST", "/api/v1/workbench/events", {"event_name": "wb_evidence_drawer_open", "props": {}})
        self._req("POST", "/api/v1/workbench/events", {"event_name": "wb_evidence_drawer_open", "props": {}})
        st, met = self._req("GET", "/api/v1/internal/metrics", who="ops")
        self.assertEqual(st, 200)
        self.assertEqual(met["north_star_weekly_closed_loops"], 1)
        self.assertEqual(met["handoff_rate"], 0.5)
        self.assertEqual(met["event_counts"]["wb_handoff_to_app"], 1)

    def test_label_feedback_rules_and_correction_metric(self) -> None:
        url = "/api/v1/workbench/events"
        ok = {"event_name": "wb_label_feedback", "props": {"claim_id": "f-leak", "feedback_type": "wrong_label", "theme_id": "seal"}}
        self.assertEqual(self._req("POST", url, ok, who="viewer")[0], 403)
        self.assertEqual(self._req("POST", url, {"event_name": "wb_label_feedback", "props": {"claim_id": "f-leak"}})[0], 400)
        bad_type = {"event_name": "wb_label_feedback", "props": {"claim_id": "f-leak", "feedback_type": "rewrite"}}
        self.assertEqual(self._req("POST", url, bad_type)[0], 400)
        self.assertEqual(self._req("POST", url, ok)[0], 202)
        self.assertEqual(self._req("POST", url, ok)[0], 202)
        confirm = {"event_name": "wb_label_feedback", "props": {"claim_id": "f-batt", "feedback_type": "confirm_cause"}}
        self.assertEqual(self._req("POST", url, confirm)[0], 202)
        self.assertEqual(len(self._events("wb_label_feedback")), 3)
        _, met = self._req("GET", "/api/v1/internal/metrics", who="ops")
        self.assertEqual(met["corrected_claims"], 1)

    def test_quota_read_does_not_consume(self) -> None:
        st, q = self._req("GET", "/api/v1/workbench/query/quota")
        self.assertEqual((st, q["remaining"], q["daily_limit"]), (200, 100, 100))
        self._req("POST", "/api/v1/workbench/query", {"product_id": "prod_ws_01"})
        for _ in range(3):
            _, q = self._req("GET", "/api/v1/workbench/query/quota")
            self.assertEqual((q["query_count"], q["remaining"]), (1, 99))

    def test_sanitize_drops_bad_values(self) -> None:
        self.assertEqual(
            sanitize_props("wb_query_execute", {"query_type": "drop table", "latency_ms": "abc", "hit_quota_limit": 0}),
            {"hit_quota_limit": False},
        )


if __name__ == "__main__":
    unittest.main()
