#!/usr/bin/env python3
"""Stage 5 structural 5-role differentiation & 3-bug-fix browser E2E check:
- Zero network refetch/flash when toggling across all 5 roles
- Role-specific 4-tile KPI grid (each role swaps 3 of 4 KPIs while retaining P0 safety)
- Dynamic module ordering & default expansion:
  * Boss: 3 urgent + 2 opp, concise Chinese-only quotes, no 95% CI, no denominator split
  * Product: 3 hardware-first urgent + 2 opp, explicit 95% 置信区间 + (38 公开评论 + 2 退货/消息) + multilingual originals
  * Brand: P0 pinned at top -> PROMOTED 1. 值得抓住的卖点与竞品反击机会 (all 3 + lead strip at TOP) -> 2. 品牌口碑减分项 (2 default)
  * Ops: 3 urgent sorted by 21d delta surge + 3 expanded Listing opportunities + header 21d delta & sites
  * CS: 3 urgent sorted by latest complaint date DESC (12-10, 12-10, 11-06) + collapsed 2. 正向口碑参考 bar -> expands to 3 on click
- 3 Bug Fixes:
  1) Vine checkbox checked [x] by default ('排除 Vine 赠品评价（当前样本含 0 条 Vine）'); unchecking includes Vine; reset re-checks it
  2) '95% 稳定区间' globally eliminated in favor of '95% 置信区间'
  3) Unified '+ 其余 N 条原话（抽屉核验）' across both Layer 1 and Layer 2
"""

from __future__ import annotations

import argparse
import sys

from playwright.sync_api import sync_playwright

from _common import CheckRunner, DEFAULT_BASE_URL, ensure_repo_on_path, ephemeral_backend, route_api_to

ensure_repo_on_path()
from backend.run_server import seed_demo_database


def run(base_url: str = DEFAULT_BASE_URL) -> int:
    runner = CheckRunner()
    errs = []
    tokens = {
        "tok_s5": {
            "tenant_id": "tenant_ws",
            "workspace_id": "ws_main",
            "user_id": "user_owner",
            "role": "admin",
        }
    }

    with ephemeral_backend(tokens=tokens, setup_db=seed_demo_database) as (ep_origin, _, _):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            pg.on("pageerror", lambda e: errs.append(str(e)))
            overview_calls = []
            pg.on(
                "request",
                lambda r: overview_calls.append(r.url) if "/api/v1/workbench/overview" in r.url else None,
            )
            route_api_to(pg, ep_origin, bearer_token="tok_s5")

            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1400)
            calls_after_load = len(overview_calls)

            role_group = pg.get_by_role("group", name="角色视角切换")

            def kpi_labels():
                return [el.inner_text().strip() for el in pg.locator(".kpi-pulse-tile .kpi-pulse-label").all()]

            # ----------------------------------------------------------------
            # 1) 老板视角（高层精简决策流）
            # ----------------------------------------------------------------
            boss_kpis = kpi_labels()
            boss_urg_sec = pg.locator("section[data-section='urgent']")
            boss_opp_sec = pg.locator("section[data-section='opportunity']")
            boss_p1_text = boss_urg_sec.locator("article").nth(1).inner_text()
            boss_opp1_text = boss_opp_sec.locator("article").first.inner_text()
            runner.check(
                "角色 1（老板）：专属 4 卡 KPI + P0 独立置顶加 3 常规风险 / 2 重点机会 + 精简中文原话（隐藏外语原文与 95% 置信区间）",
                boss_kpis == ["本品综合星级 · 健康分", "安全预警（P0 置顶）", "综合估算 NPS（含星级评价）", "改良闭环进度（同步自专家）"]
                and boss_urg_sec.locator("article").count() == 4
                and boss_opp_sec.locator("article").count() == 2
                and "95% 置信区间" not in boss_p1_text
                and "公开评论 38" not in boss_p1_text
                and "The lid seal started leaking" not in boss_p1_text
                and "每天使用一个月后盖子密封圈开始漏" in boss_p1_text
                and "+ 其余 4 条原话（抽屉核验）" in boss_p1_text
                and "+ 其余 7 条原话（抽屉核验）" in boss_opp1_text,
                f"kpis={boss_kpis} urg={boss_urg_sec.locator('article').count()}",
            )

            # ----------------------------------------------------------------
            # 2) 产品视角（深度工程排查流）
            # ----------------------------------------------------------------
            role_group.get_by_role("button", name="产品").click()
            pg.wait_for_timeout(250)
            prod_kpis = kpi_labels()
            prod_kpi_all = pg.locator(".kpi-pulse-grid").inner_text()
            prod_urg_titles = [el.inner_text().strip() for el in pg.locator("section[data-section='urgent'] article h3").all()]
            prod_p1_text = pg.locator("section[data-section='urgent'] article").nth(1).inner_text()
            runner.check(
                "角色 2（产品）：切换工程专属 4 卡 KPI + 硬件故障置顶（统一 P1>P2 分级）+ 完整 95% 置信区间 / 分母拆解 / 外语原文",
                prod_kpis == ["安全预警（P0 硬件隐患）", "硬件/功能类负面聚焦", "可计数样本与统计口径", "待研发闭环项"]
                and "12 条" in prod_kpi_all
                and "估算 NPS" in prod_kpi_all
                and "95% 置信区间" in prod_kpi_all
                and prod_urg_titles[0] == "电气与过热安全隐患"
                and prod_urg_titles[1] == "核心功能失效与故障"
                and set(prod_urg_titles[1:4]) == {"核心功能失效与故障", "尺寸与适配兼容性问题", "密封渗漏与防水失效"}
                and len(prod_urg_titles) == 4
                and "95% 置信区间" in prod_p1_text
                and "公开评论 38" in prod_p1_text
                and "Nach zwei Wochen zeigt das Display" in prod_p1_text,
                f"kpis={prod_kpis} | titles={prod_urg_titles}",
            )

            # ----------------------------------------------------------------
            # 3) 品牌视角（P0 置顶保底 -> 卖点反击机会上移首位全展开 -> 口碑减分项下移）
            # ----------------------------------------------------------------
            role_group.get_by_role("button", name="品牌").click()
            pg.wait_for_timeout(250)
            brand_kpis = kpi_labels()
            p0_pin_y = pg.locator("section[data-section='p0-pin']").bounding_box()["y"]
            opp_y = pg.locator("section[data-section='opportunity']").bounding_box()["y"]
            urg_y = pg.locator("section[data-section='urgent']").bounding_box()["y"]
            strip_y = pg.locator("section[data-section='opportunity'] .overview-matrix-strip").bounding_box()["y"]
            first_opp_card_y = pg.locator("section[data-section='opportunity'] article").first.bounding_box()["y"]
            brand_opp_count = pg.locator("section[data-section='opportunity'] article").count()
            brand_detractor_count = pg.locator("section[data-section='urgent'] article").count()
            runner.check(
                "角色 3（品牌）：专属 4 卡 KPI + 结构重组（P0 置顶 → 纯净卖点机会上移全展开且领先条居顶 → 口碑减分项下移）",
                brand_kpis == ["竞品短板最大领先", "综合估算 NPS（口碑心智）", "可放大正向卖点", "品牌安全红线（P0 置顶）"]
                and p0_pin_y < opp_y < urg_y
                and strip_y < first_opp_card_y
                and brand_opp_count == 2
                and brand_detractor_count >= 2,
                f"y: p0={round(p0_pin_y)} < opp={round(opp_y)} < det={round(urg_y)} | strip={round(strip_y)} < card={round(first_opp_card_y)} | counts={brand_opp_count}/{brand_detractor_count}",
            )

            # ----------------------------------------------------------------
            # 4) 运营视角（差评止损与转化流）
            # ----------------------------------------------------------------
            role_group.get_by_role("button", name="运营").click()
            pg.wait_for_timeout(250)
            ops_kpis = kpi_labels()
            ops_kpi2_text = pg.locator(".kpi-pulse-tile").nth(1).inner_text()
            ops_urg_titles = [el.inner_text().strip() for el in pg.locator("section[data-section='urgent'] article h3").all()]
            ops_opp_count = pg.locator("section[data-section='opportunity'] article").count()
            ops_p1_text = pg.locator("section[data-section='urgent'] article").nth(1).inner_text()
            runner.check(
                "角色 4（运营）：专属 4 卡 KPI + 按近 21 天环比排序 + 纯净合规 Listing 卖点过滤泛情绪主题 + 卡片前置环比与站点",
                ops_kpis == ["本品综合星级波动", "近期升温最快风险", "Listing 卖点反击机会", "安全合规底线（P0 置顶）"]
                and "+6.64pp" in ops_kpi2_text
                and ops_urg_titles[0] == "电气与过热安全隐患"
                and ops_urg_titles[1] == "核心功能失效与故障"
                and set(ops_urg_titles[1:4]) == {"核心功能失效与故障", "密封渗漏与防水失效", "尺寸与适配兼容性问题"}
                and len(ops_urg_titles) == 4
                and ops_opp_count == 1
                and "近 21 天环比 +6.64pp" in ops_p1_text
                and "DE / US · 德/英" in ops_p1_text
                and "95% 置信区间" not in ops_p1_text,
                f"kpis={ops_kpis} | titles={ops_urg_titles} | opp={ops_opp_count}",
            )

            # ----------------------------------------------------------------
            # 5) 客服视角（客诉响应与工单流）
            # ----------------------------------------------------------------
            role_group.get_by_role("button", name="客服").click()
            pg.wait_for_timeout(250)
            cs_kpis = kpi_labels()
            cs_kpi2_text = pg.locator(".kpi-pulse-tile").nth(1).inner_text()
            cs_urg_titles = [el.inner_text().strip() for el in pg.locator("section[data-section='urgent'] article h3").all()]
            cs_p1_text = pg.locator("section[data-section='urgent'] article").nth(1).inner_text()
            cs_opp_collapsed = pg.locator("[data-testid=cs-opp-collapsed-bar]").count() == 1
            cs_opp_cards_before = pg.locator("section[data-section='opportunity'] article").count()
            pg.locator("[data-testid=cs-opp-collapsed-bar] button").click()
            pg.wait_for_timeout(200)
            cs_opp_cards_after = pg.locator("section[data-section='opportunity'] article").count()
            runner.check(
                "角色 5（客服）：专属 4 卡 KPI + 最新日期倒序（同日按负面条数降序）+ 正向卖点默认折叠可展开",
                cs_kpis == ["高危安全客诉（P0 置顶）", "私有渠道待关注", "多语种差评站点覆盖", "已转交专家跟进"]
                and "10 条" in cs_kpi2_text
                and cs_urg_titles[:3] == ["电气与过热安全隐患", "核心功能失效与故障", "密封渗漏与防水失效"]
                and len(cs_urg_titles) == 4
                and "最近：2026-12-10" in cs_p1_text
                and "2026-12-10" in cs_p1_text
                and cs_opp_collapsed
                and cs_opp_cards_before == 0
                and cs_opp_cards_after == 2,
                f"kpis={cs_kpis} | titles={cs_urg_titles} | opp={cs_opp_cards_before}->{cs_opp_cards_after}",
            )

            # Zero extra network refetch when toggling across all 5 roles!
            runner.check(
                "性能与无闪烁：5 角色连续切换触发 0 次额外 /overview 接口重载",
                len(overview_calls) == calls_after_load,
                f"before={calls_after_load}, after={len(overview_calls)}",
            )

            # ----------------------------------------------------------------
            # Bug Fix 1, 2, 3 checks
            # ----------------------------------------------------------------
            role_group.get_by_role("button", name="老板").click()
            pg.wait_for_timeout(200)
            vine_cb = pg.get_by_label("排除 Vine 赠品评价")
            vine_text_default = pg.locator(".slice-vine-toggle").inner_text()
            default_checked = vine_cb.is_checked()
            vine_cb.uncheck()
            pg.wait_for_timeout(500)
            unchecked_text = pg.locator(".slice-vine-toggle").inner_text()
            unchecked_state = not vine_cb.is_checked()
            pg.get_by_role("button", name="重置筛选").click()
            pg.wait_for_timeout(500)
            rechecked_state = vine_cb.is_checked()
            runner.check(
                "Bug 1（Vine 复选框语义）：默认已勾选 [x] 排除 Vine，取消勾选变为纳入，重置后恢复勾选",
                default_checked
                and "排除 Vine 赠品评价（当前样本含 0 条 Vine）" in vine_text_default
                and unchecked_state
                and "已纳入 0 条 Vine" in unchecked_text
                and rechecked_state,
                f"default={default_checked} ({vine_text_default}) | unchecked={unchecked_state} ({unchecked_text})",
            )

            # Bug 2: Zero '95% 稳定区间' anywhere on Overview, Drawer, or Product Detail
            role_group.get_by_role("button", name="产品").click()
            pg.wait_for_timeout(200)
            ov_full = pg.locator("main").inner_text()
            pg.locator("section[data-section='urgent'] article button.card-link-btn").first.click()
            pg.wait_for_timeout(300)
            dlg_full = pg.get_by_role("dialog").inner_text()
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(200)
            pg.goto(f"{base_url}/#/products/prod_ws_01")
            pg.wait_for_timeout(1200)
            pd_full = pg.locator("main").inner_text()
            runner.check(
                "Bug 2（统计术语）：全局消除「95% 稳定区间」，统一采用规范术语「95% 置信区间」",
                "95% 稳定区间" not in ov_full
                and "95% 稳定区间" not in dlg_full
                and "95% 稳定区间" not in pd_full
                and "95% 置信区间" in ov_full
                and "95% 置信区间" in dlg_full
                and "95% 置信区间" in pd_full,
            )

            browser.close()

    runner.check("Stage 5 全程无脚本错误", not errs, errs)
    return runner.summary()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Stage 5 structural 5-role differentiation E2E check.")
    parser.add_argument("--base", default=DEFAULT_BASE_URL)
    args = parser.parse_args()
    return run(args.base.rstrip("/"))


if __name__ == "__main__":
    sys.exit(main())
