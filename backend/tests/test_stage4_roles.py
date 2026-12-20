"""Stage 4 backend tests: Theme x Role customized guidance uniqueness, role ordering, and competitor gap math."""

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


FORBIDDEN_SELLER_WORDS = ("置信度", "证据", "配额", "VOC", "SSOT", "DIH", "MCP", "BVS", "SCN", "AGT-", "Momcozy")
ROLES = ("老板", "产品", "品牌", "运营", "客服")


class Stage4RolesTest(unittest.TestCase):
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

    def test_theme_role_notes_unique_per_role_and_clean(self) -> None:
        status, ov = self.router.handle_request(
            "GET", "/api/v1/workbench/overview", headers=self.auth, query_params={"all": "1"}
        )
        self.assertEqual(status, 200)
        findings = ov["findings"]
        # PRD v1.2 Item 5: 5 risks + 2 pure advantages (THM-PQ-07 40% neg excluded from pure selling points)
        self.assertEqual(len(findings), 7)

        for role in ROLES:
            notes = [f["role_note"][role] for f in findings]
            # Every card within the same role must have a distinct, theme-specific recommendation
            self.assertEqual(len(notes), len(set(notes)), f"Duplicate role_note in role {role}: {notes}")
            for f in findings:
                note = f["role_note"][role]
                self.assertTrue(len(note) >= 12)
                self.assertNotIn(f["theme_name"], note, f"Note repeated full theme name: {note}")
                for bad in FORBIDDEN_SELLER_WORDS:
                    self.assertNotIn(bad, note, f"Forbidden word {bad} in {role} note: {note}")

    def test_product_role_prioritizes_hardware_and_safety_always_pinned(self) -> None:
        status, ov = self.router.handle_request(
            "GET", "/api/v1/workbench/overview", headers=self.auth, query_params={"all": "1"}
        )
        self.assertEqual(status, 200)
        urgent = [f for f in ov["findings"] if f["layer"] == "urgent"]
        for role in ROLES:
            ordered = sorted(urgent, key=lambda f: (0 if f["is_safety"] else 1, f["role_order"][role]))
            self.assertTrue(ordered[0]["is_safety"], f"Safety P0 not pinned first for {role}")

        prod_ordered = sorted(urgent, key=lambda f: (0 if f["is_safety"] else 1, f["role_order"]["产品"]))
        # Right after P0 safety, Product role puts core hardware/functional faults first
        self.assertEqual(prod_ordered[1]["theme_id"], "THM-PQ-05")
        self.assertIn("THM-PQ-07", [f["theme_id"] for f in prod_ordered[1:4]])

    def test_competitor_gap_math_is_self_consistent(self) -> None:
        status, ov = self.router.handle_request(
            "GET", "/api/v1/workbench/overview", headers=self.auth, query_params={"all": "1"}
        )
        self.assertEqual(status, 200)
        gaps = ov["competitor_gap_opportunities"]
        self.assertGreaterEqual(len(gaps), 1)
        for g in gaps:
            own_neg = g["own_neg_pct"] if g["own_neg_pct"] is not None else 0.0
            comp_med = g["competitor_median_neg_pct"]
            expected_adv = round(comp_med - own_neg, 1)
            self.assertAlmostEqual(g["advantage_pp"], expected_adv, places=1)


if __name__ == "__main__":
    unittest.main()
