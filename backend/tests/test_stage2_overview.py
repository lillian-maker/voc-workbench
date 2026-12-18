"""Stage 2 Overview backend verification:
- Exhaustive 60-theme dual-state positive label map with zero negative-stem leakage
- Layer-2 opportunity titles/themes/summaries/role_notes never leak negative stems
- Full quote closure (THM-UD-08 returns all 8 quotes; total_quotes_count == numerator)
- Explicit 21-day delta window metadata explaining P0 2.50% (1/40) vs +7.14pp (1/14 vs 0/26)
- Strict arithmetic closure between header voice breakdown and channel filter totals (38 + 120 = 158, + 10 = 168)
- kpi_pulse.launched_actions_count distinguishes States A / B / C for Effect Review
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.analytics.workspace_views import THEME_POSITIVE_LABELS, positive_theme_label
from backend.api.server import VocApiRouter
from backend.core.db import Database
from backend.run_server import seed_demo_database


_FORBIDDEN_NEG_STEMS = re.compile(
    r"(异常|失效|隐患|破损|渗漏|故障|差评|伤害|风险|异味|有害|即损|无法|磨损|瑕疵|缺陷|廉价|不佳|"
    r"噪音|震动|波动|困难|不清|缺失|问题|不便|不满|劣势|延迟|超期|丢失|未收到|不足|错发|混淆|"
    r"少发|漏发|二手|不透明|缺货|断货|慢|失联|繁琐|门槛高|争议|不符|色差|误导|虚标|夸大|不准|歧义|疑虑|落差)"
)
_CORE_THEMES_PATH = Path(__file__).resolve().parent.parent / "nlp" / "themes_60_core.json"


class Stage2OverviewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        seed_demo_database(self.db)
        self.router = VocApiRouter(
            self.db,
            {
                "sage_internal_dev_token": {
                    "tenant_id": "tenant_ws",
                    "workspace_id": "ws_main",
                    "user_id": "user_owner",
                    "role": "admin",
                }
            },
        )
        self.headers = {"Authorization": "Bearer sage_internal_dev_token"}

    def tearDown(self) -> None:
        self.db.close()

    def _get(self, path: str, query=None):
        st, body = self.router.handle_request("GET", path, headers=self.headers, query_params=query or {})
        self.assertEqual(st, 200, body)
        return body

    def _post(self, path: str, body):
        st, resp = self.router.handle_request("POST", path, headers=self.headers, body=body)
        self.assertIn(st, (200, 201), resp)
        return resp

    def test_all_60_themes_have_clean_positive_labels(self) -> None:
        raw = json.loads(_CORE_THEMES_PATH.read_text(encoding="utf-8"))
        themes = raw["themes"]
        self.assertEqual(len(themes), 60)
        for t in themes:
            tid = t["theme_id"]
            self.assertIn(tid, THEME_POSITIVE_LABELS, f"Missing positive label for {tid}")
            pos = positive_theme_label(tid, t["name_cn"])
            self.assertIsNone(
                _FORBIDDEN_NEG_STEMS.search(pos),
                f"Negative stem leaked into positive label for {tid}: {pos}",
            )

    def test_layer2_opportunities_have_zero_negative_stem_leakage(self) -> None:
        ov = self._get("/api/v1/workbench/overview", {"all": "1"})
        opps = [f for f in ov["findings"] if f["layer"] == "opportunity"]
        self.assertEqual(len(opps), 3)
        battery = next(f for f in opps if f["theme_id"] == "THM-PQ-07")
        self.assertEqual(battery["title"], "电池续航与充电表现")
        self.assertEqual(battery["theme_name"], "电池续航与充电表现")
        self.assertEqual(battery["negative_label"], "电池续航与充电异常")
        self.assertNotIn("异常", battery["title"])
        self.assertNotIn("异常", battery["summary"])
        for opp in opps:
            self.assertNotIn("（竞品短板反击）", opp["title"])
            self.assertNotIn("暖芽便携恒温温奶器 Pro", opp["title"])
            self.assertIsNone(_FORBIDDEN_NEG_STEMS.search(opp["title"]), opp["title"])
            self.assertIsNone(_FORBIDDEN_NEG_STEMS.search(opp["theme_name"]), opp["theme_name"])
            for role, note in opp["role_note"].items():
                self.assertNotIn("异常", note, f"{opp['theme_id']} {role}: {note}")
                self.assertNotIn("失效", note, f"{opp['theme_id']} {role}: {note}")

    def test_portability_quote_count_closes_8_of_8(self) -> None:
        ov = self._get("/api/v1/workbench/overview", {"all": "1"})
        portability = next(
            f for f in ov["findings"] if f["layer"] == "opportunity" and f["theme_id"] == "THM-UD-08"
        )
        self.assertEqual(portability["numerator"], 8)
        self.assertEqual(portability["total_quotes_count"], 8)
        self.assertEqual(len(portability["quotes"]), 8)

    def test_p0_delta_window_metadata_explains_250_vs_714(self) -> None:
        ov = self._get("/api/v1/workbench/overview", {"all": "1"})
        p0 = next(f for f in ov["findings"] if f["is_safety"])
        # Includes both Amazon US 1-star review (v_01) AND Zendesk overheating ticket (v_zd_01)
        self.assertEqual(p0["numerator"], 2)
        self.assertEqual(p0["denominator"], 48)
        self.assertAlmostEqual(p0["rate_pct"], 4.17)
        self.assertEqual(p0["delta_text"], "+9.09pp")
        self.assertEqual(p0["delta_window_days"], 21)
        self.assertEqual(p0["delta_window_label"], "近 21 天环比")
        self.assertEqual(p0["delta_current_numerator"], 2)
        self.assertEqual(p0["delta_current_denominator"], 22)
        self.assertIn("2/22", p0["delta_detail"])
        self.assertIn("0/26", p0["delta_detail"])

    def test_header_voice_breakdown_closes_against_channel_filter(self) -> None:
        ov = self._get("/api/v1/workbench/overview")
        sources = {s["domain"]: s["count"] for s in ov["available_filters"]["sources"]}
        self.assertEqual(ov["own_review_voices_count"], 38)
        self.assertEqual(ov["own_private_voices_count"], 10)
        self.assertEqual(ov["own_voices_count"], 48)
        self.assertEqual(ov["competitor_review_voices_count"], 120)
        self.assertEqual(ov["competitor_voices_count"], 120)
        self.assertEqual(
            ov["own_review_voices_count"] + ov["competitor_review_voices_count"],
            sources["review"],
        )
        private_sum = sum(cnt for dom, cnt in sources.items() if dom != "review")
        self.assertEqual(ov["own_private_voices_count"], private_sum)
        self.assertEqual(ov["own_voices_count"] + ov["competitor_voices_count"], ov["total_voices"])

    def test_effect_review_three_state_counts(self) -> None:
        # State A: 0 actions
        ov_a = self._get("/api/v1/workbench/overview")
        self.assertEqual(ov_a["kpi_pulse"]["total_actions_count"], 0)
        self.assertEqual(ov_a["kpi_pulse"]["launched_actions_count"], 0)

        # State B: handed off, waiting for Sage App launch callback
        handoff = self._post(
            "/api/v1/workbench/actions/handoff",
            {
                "product_id": "prod_ws_01",
                "theme_id": "THM-PQ-10",
                "title": "密封渗漏与防水失效",
                "severity": "P1",
                "item_type": "improve",
            },
        )
        ov_b = self._get("/api/v1/workbench/overview")
        self.assertEqual(ov_b["kpi_pulse"]["total_actions_count"], 1)
        self.assertEqual(ov_b["kpi_pulse"]["launched_actions_count"], 0)

        # State C: launched milestone received
        self._post(
            f"/api/v1/workbench/actions/{handoff['action_id']}/status",
            {"app_status": "launched", "launched_at": "2026-12-15T00:00:00Z"},
        )
        ov_c = self._get("/api/v1/workbench/overview")
        self.assertEqual(ov_c["kpi_pulse"]["total_actions_count"], 1)
        self.assertEqual(ov_c["kpi_pulse"]["launched_actions_count"], 1)


if __name__ == "__main__":
    unittest.main()
