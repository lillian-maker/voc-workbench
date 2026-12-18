"""Stage 6 backend tests: aggregated private_all channel filter across overview & smart query."""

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


class Stage6PrivateChannelTest(unittest.TestCase):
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
                }
            },
        )
        self.auth = {"Authorization": "Bearer tok_admin"}

    def tearDown(self) -> None:
        self.db.close()

    def test_overview_private_all_aggregates_all_non_review_channels(self) -> None:
        status, ov = self.router.handle_request(
            "GET",
            "/api/v1/workbench/overview",
            headers=self.auth,
            query_params={"source_domain": "private_all", "all": "1"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(ov["total_voices"], 10)
        self.assertEqual(ov["own_review_voices_count"], 0)
        self.assertEqual(ov["own_private_voices_count"], 10)
        self.assertEqual(ov["own_countable_voices_count"], 10)
        self.assertEqual(ov["active_filters"]["source_domain"], "private_all")
        # P0 Zendesk overheating ticket + seal leakage + core function all surface cleanly
        tids = {f["theme_id"] for f in ov["findings"]}
        self.assertIn("THM-PQ-01", tids)
        self.assertIn("THM-PQ-10", tids)
        self.assertIn("THM-PQ-05", tids)

    def test_smart_query_private_all_excludes_public_reviews(self) -> None:
        status, res = self.router.handle_request(
            "POST",
            "/api/v1/workbench/query",
            headers=self.auth,
            body={"query": "全部私有渠道反馈", "source_domain": "private_all", "limit": 50},
        )
        self.assertEqual(status, 200)
        self.assertEqual(res["total_matched"], 10)
        domains = {q["source_domain"] for q in res["quotes"]}
        self.assertNotIn("review", domains)
        self.assertEqual(domains, {"return", "service_ticket", "buyer_message", "order"})


if __name__ == "__main__":
    unittest.main()
