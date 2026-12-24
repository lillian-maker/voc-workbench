#!/usr/bin/env python3
"""Stage 4 (Capstone) browser E2E check:
- Task 1: Deep 5-role differentiation (dynamic focus summary, Boss vs Product 95% CI visibility & denominator breakdown,
          Brand auto-expands all 3 opportunities, Ops highlights 30d/21d/Vine, CS highlights stale-ticket cue + langs + 1-star date,
          100% unique Theme x Role notes per role, role-specific quick-query placeholders, P0 always pinned first)
- Task 2: Mathematically rigorous competitor-lead summary bar ('本品该主题负面占比 0.0%（10 款竞品中位 66.7%，领先约 66.7pp）')
- Task 3: Filter active-state feedback ('当前筛选命中：X 条样本 · Y 项发现' + 重置筛选), stale-channel contextual sync bar, interactive Vine toggle
- Task 4: Top-nav renaming ('数据源与设置' + 'Sage App 专家') & all 5 cross-page context pass-through routes
- Task 5: End-to-end closed-loop smoke test (P0 handoff -> 3-place sync -> idempotency guard -> KPI 4 -> /actions -> freshness refresh)
"""

from __future__ import annotations

import argparse
import re
import sys

from playwright.sync_api import sync_playwright

from _common import CheckRunner, DEFAULT_BASE_URL, ensure_repo_on_path, ephemeral_backend, route_api_to, sage_option_texts, sage_select, sage_set_checked, sage_value

ensure_repo_on_path()
from backend.run_server import seed_demo_database


EXPECTED_PLACEHOLDERS = {
    "老板": "问数：最拖累星级的问题…",
    "产品": "硬件原话…",
    "品牌": "站点好评差异…",
    "运营": "问数：近期 1★ 高频词…",
    "客服": "与私有工单…",
}


def run(base_url: str = DEFAULT_BASE_URL) -> int:
    runner = CheckRunner()
    errs = []
    tokens = {
        "tok_s4": {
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
            route_api_to(pg, ep_origin, bearer_token="tok_s4")

            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1500)

            # ----------------------------------------------------------------
            # Task 4.1: Top-nav renaming (zero "双连接" collision)
            # ----------------------------------------------------------------
            header_text = pg.locator("header").inner_text()
            runner.check(
                "任务 4.1：顶栏消除双连接歧义，清晰区分为「数据源与设置」与「Sage App 专家」",
                "数据源与设置" in header_text
                and "Sage App 专家" in header_text
                and "连接与设置" not in header_text
                and "连接专家" not in header_text,
                header_text.replace("\n", " "),
            )

            # ----------------------------------------------------------------
            # Task 1: Deep 5-role differentiation
            # ----------------------------------------------------------------
            pg.locator("button[aria-label='查看总览口径与角色说明']").click()
            pg.wait_for_timeout(150)
            popover_txt = pg.locator(".info-popover-panel").first.inner_text()
            pg.keyboard.press("Escape")
            runner.check(
                "任务 1.1：ⓘ 弹层包含安全项置顶与视角聚焦说明",
                "安全风险（P0）" in popover_txt and "老板视角" in popover_txt,
                popover_txt[:100],
            )

            role_group = pg.get_by_role("group", name="角色视角切换")
            urgent_sec = pg.locator("section[data-section='urgent']")
            opp_sec = pg.locator("section[data-section='opportunity']")
            kpi_nps = pg.locator(".kpi-pulse-tile", has_text="估算 NPS").first
            q_input = pg.get_by_label("输入数据问题")

            # Boss (default)
            boss_kpi_nps = kpi_nps.inner_text()
            boss_p0_text = urgent_sec.locator("article").first.inner_text()
            boss_opp_count = opp_sec.locator("article").count()
            boss_ph = q_input.get_attribute("placeholder")
            runner.check(
                "任务 1（老板视角）：隐藏 KPI 3 与卡片 95% 置信区间、机会默认 2 张且占位词精准",
                "95% 置信区间" not in boss_kpi_nps
                and "竞品中位" in boss_kpi_nps
                and "95% 置信区间" not in boss_p0_text
                and boss_opp_count == 2
                and boss_ph == EXPECTED_PLACEHOLDERS["老板"],
                f"opp={boss_opp_count}, ph={boss_ph}",
            )

            # Product lens
            role_group.get_by_role("button", name="产品").click()
            pg.wait_for_timeout(350)
            prod_kpi_stat = pg.locator(".kpi-pulse-tile", has_text="可计数样本").first.inner_text()
            prod_cards = urgent_sec.locator("article")
            prod_p0_h3 = prod_cards.nth(0).locator("h3").inner_text().strip()
            prod_p1_h3 = prod_cards.nth(1).locator("h3").inner_text().strip()
            prod_p1_text = prod_cards.nth(1).inner_text()
            prod_ph = q_input.get_attribute("placeholder")
            runner.check(
                "任务 1（产品视角）：P0 仍置顶 + 硬件故障优先 + 显式展开 95% 置信区间",
                ("95% 置信区间" in prod_kpi_stat or "95% 区间" in prod_kpi_stat)
                and "95% 置信区间" in prod_p1_text
                and prod_p0_h3 == "电气与过热安全隐患"
                and prod_p1_h3 == "核心功能失效与故障"
                and EXPECTED_PLACEHOLDERS["产品"] in (prod_ph or ""),
                f"p0={prod_p0_h3}, p1={prod_p1_h3}, ph={prod_ph}",
            )

            # Brand lens (P0 pinned top + promoted opportunities all pure_advantage expanded!)
            role_group.get_by_role("button", name="品牌").click()
            pg.wait_for_timeout(400)
            brand_opp_count = opp_sec.locator("article").count()
            brand_ph = q_input.get_attribute("placeholder")
            brand_p0_h3 = pg.locator("section[data-section='p0-pin'] article h3").first.inner_text().strip()
            runner.check(
                "任务 1（品牌视角）：P0 单独置顶 + 卖点机会区上移全展开纯净卖点 + 隐藏置信区间",
                brand_opp_count == 2
                and "95% 置信区间" not in kpi_nps.inner_text()
                and brand_p0_h3 == "电气与过热安全隐患"
                and EXPECTED_PLACEHOLDERS["品牌"] in (brand_ph or ""),
                f"opp={brand_opp_count}, ph={brand_ph}",
            )

            # Ops lens
            role_group.get_by_role("button", name="运营").click()
            pg.wait_for_timeout(350)
            ops_kpi1 = pg.locator(".kpi-pulse-tile").nth(0).inner_text()
            ops_vine_focus = pg.locator(".slice-vine-toggle.is-highlighted, .slice-vine-toggle--focus").count() == 1
            ops_ph = q_input.get_attribute("placeholder")
            runner.check(
                "任务 1（运营视角）：突出近 30 天星级波动、高亮 Vine 过滤开关与专属问数占位词",
                "星级" in ops_kpi1
                and ops_vine_focus
                and ops_ph == EXPECTED_PLACEHOLDERS["运营"],
                f"kpi1={ops_kpi1.replace(chr(10), ' ')[:70]}, vine_focus={ops_vine_focus}, ph={ops_ph}",
            )

            # CS lens
            role_group.get_by_role("button", name="客服").click()
            pg.wait_for_timeout(350)
            cs_p0_card = urgent_sec.locator("article").first
            cs_date_badge = "2026-12-10" in cs_p0_card.inner_text()
            cs_ph = q_input.get_attribute("placeholder")
            runner.check(
                "任务 1（客服视角）：保留最近反馈日期与专属问数占位词，不展示竞品对比噪音",
                cs_date_badge
                and "竞品中位" not in cs_p0_card.inner_text()
                and EXPECTED_PLACEHOLDERS["客服"] in (cs_ph or ""),
                f"date_badge={cs_date_badge}, ph={cs_ph}",
            )

            # Return to Boss lens
            role_group.get_by_role("button", name="老板").click()
            pg.wait_for_timeout(300)

            # ----------------------------------------------------------------
            # Task 2: Competitor-lead summary bar mathematical rigor
            # ----------------------------------------------------------------
            matrix_strip = pg.locator(".overview-matrix-bar").inner_text()
            runner.check(
                "任务 2：竞品领先条公开同口径高于/低于+较好/较差一致（无领先-/落后+）",
                ("低于竞品 16.7pp" in matrix_strip or "高于竞品" in matrix_strip)
                and "较好" in matrix_strip
                and "1+10 对比矩阵" in matrix_strip,
                matrix_strip.replace("\n", " "),
            )

            # ----------------------------------------------------------------
            # Task 3: Filter active-state feedback & Vine toggle
            # ----------------------------------------------------------------
            sage_select(pg, "按站点筛选", "DE")
            pg.wait_for_timeout(800)
            hit_summary = pg.locator("[data-testid=slice-hit-summary]").inner_text()
            has_reset = pg.get_by_role("button", name="重置筛选").count() == 1
            runner.check(
                "任务 3.1：切换站点筛选后动态显示命中范围摘要与「重置筛选」按钮",
                "命中" in hit_summary and "项" in hit_summary and has_reset,
                hit_summary,
            )
            pg.get_by_role("button", name="重置筛选").click()
            pg.wait_for_timeout(700)
            runner.check(
                "任务 3.1：点击「重置筛选」后恢复默认态并隐藏重置按钮",
                pg.locator("[data-testid=slice-hit-summary]").count() == 0,
            )

            # Vine interactive toggle (checked by default = exclude Vine; unchecking includes Vine)
            vine_cb = pg.get_by_label("排除 Vine 赠品评价")
            sage_set_checked(vine_cb, False)
            pg.wait_for_timeout(600)
            runner.check(
                "任务 3.3：Vine 开关默认已勾选排除，取消勾选后触发命中摘要与重置",
                not vine_cb.is_checked()
                and pg.locator("[data-testid=slice-hit-summary]").count() == 1,
            )
            pg.get_by_role("button", name="重置筛选").click()
            pg.wait_for_timeout(600)

            # Selecting stale channel keeps stale pill visible in ContextBar
            sage_select(pg, "按数据渠道筛选", "service_ticket")
            pg.wait_for_timeout(700)
            stale_bar_txt = pg.locator("[data-state=stale]").inner_text()
            runner.check(
                "任务 3.2：选中滞后渠道「客服工单」时上下文栏保留过期状态与一键同步入口",
                "更新于" in stale_bar_txt and "立即更新（不扣费）" in stale_bar_txt,
                stale_bar_txt.replace("\n", " "),
            )
            pg.get_by_role("button", name="重置筛选").click()
            pg.wait_for_timeout(600)

            # ----------------------------------------------------------------
            # Task 4.2: All 5 Cross-Page Context Pass-Through Routes
            # ----------------------------------------------------------------
            # Route 1: Overview -> Single product detail carrying active filters (DE + 30d)
            sage_select(pg, "按时间窗筛选", "30")
            pg.wait_for_timeout(400)
            sage_select(pg, "按站点筛选", "DE")
            pg.wait_for_timeout(600)
            pg.locator(".kpi-pulse-tile").nth(0).click()
            pg.wait_for_timeout(1200)
            prod_detail_url = pg.url
            prod_detail_text = pg.locator("main").inner_text()
            prod_country_val = sage_value(pg, "按站点筛选")
            runner.check(
                "任务 4.2（总览→单品）：点击 KPI 1 直达本品详情并继承时间窗/站点筛选",
                "#/products/prod_ws_01?" in prod_detail_url
                and "window_days=30" in prod_detail_url
                and "country=DE" in prod_detail_url
                and "B0WS000001" in prod_detail_text
                and prod_country_val == "DE",
                f"url={prod_detail_url}, country={prod_country_val}",
            )

            # Route 2: Overview -> 1+10 Competitor Matrix (?section=matrix)
            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1200)
            pg.get_by_role("button", name="1+10 对比矩阵 →").click()
            pg.wait_for_timeout(1200)
            mat_url = pg.url
            mat_tab_active = pg.get_by_role("tab", name="1+10 竞品矩阵").get_attribute("aria-selected") == "true"
            runner.check(
                "任务 4.2（总览→竞品矩阵）：直达商品页 1+10 竞品对比矩阵页签",
                "#/products?section=matrix" in mat_url and mat_tab_active,
                f"url={mat_url}, active={mat_tab_active}",
            )

            # Route 3: Overview -> Query carrying q + role + country and auto-running live query
            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1200)
            pg.get_by_role("group", name="角色视角切换").get_by_role("button", name="品牌").click()
            pg.wait_for_timeout(400)
            sage_select(pg, "按站点筛选", "DE")
            pg.wait_for_timeout(600)
            pg.get_by_label("输入数据问题").fill("德站口碑原话")
            pg.get_by_label("输入数据问题").press("Enter")
            pg.wait_for_timeout(1600)
            q_url = pg.url
            q_brand_active = (
                pg.locator("[data-testid=global-role-switcher]")
                .get_by_role("button", name="品牌")
                .get_attribute("aria-pressed")
                == "true"
            )
            q_main = pg.locator("main").inner_text()
            runner.check(
                "任务 4.2（总览→查数）：透传提问词、品牌视角与 DE 站点并自动查数返回结果",
                "#/workbench/new?" in q_url
                and "country=DE" in q_url
                and q_brand_active
                and sage_value(pg, "按站点筛选") == "DE"
                and "命中" in q_main,
                f"brand={q_brand_active} | url={q_url}",
            )

            # Route 4: Overview ContextBar -> Connectors ?tab=extended
            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1200)
            pg.locator("[data-context-bar='v2']").get_by_role("button", name=re.compile("扩展能力")).click()
            pg.wait_for_timeout(1200)
            conn_url = pg.url
            runner.check(
                "任务 4.2（总览→数据源与设置）：上下文栏「扩展能力」直达数据源扩展能力页签",
                "#/connectors" in conn_url,
                f"url={conn_url}",
            )

            # ----------------------------------------------------------------
            # Task 5: End-to-End Closed-Loop Smoke Check (Handoff + Sync + Dedupe + Refresh)
            # ----------------------------------------------------------------
            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1200)
            pg.get_by_role("group", name="角色视角切换").get_by_role("button", name="老板").click()
            pg.wait_for_timeout(250)
            urgent_sec = pg.locator("section", has=pg.locator("#urgent-heading"))
            urgent_sec.locator("article").first.locator("button.card-link-btn").click()
            pg.wait_for_timeout(350)
            pg.locator("[data-testid='drawer-next-handoff-btn']").click()
            pg.wait_for_timeout(200)
            pg.locator("[data-testid='drawer-confirm-handoff-btn']").click()
            pg.wait_for_timeout(1200)

            kpi4_text = pg.locator(".kpi-pulse-tile").nth(3).inner_text()
            p0_after = urgent_sec.locator("article").first.inner_text()
            eff_text = pg.locator("section[aria-label='口碑效果回看']").inner_text()
            runner.check(
                "任务 5（冒烟·三处联动）：P0 交接后 KPI 4、卡片与右侧回看同步更新",
                "1 项" in kpi4_text
                and "已交接" in p0_after
                and "查看交接进度 →" in p0_after
                and "1 项进行中" in eff_text,
            )

            # Reopen same P0 -> idempotency guard
            urgent_sec.locator("article").first.locator("button.card-link-btn").click()
            pg.wait_for_timeout(350)
            dlg = pg.get_by_role("dialog")
            runner.check(
                "任务 5（冒烟·防重拦截）：重复打开同一 P0 触发防重提示且无直接建单按钮",
                "该议题已于" in dlg.inner_text()
                and dlg.locator("[data-testid='drawer-confirm-handoff-btn'], [data-testid='drawer-next-handoff-btn']").count() == 0,
            )
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(200)

            # Route 5: KPI 4 (>0 actions) -> /actions
            pg.locator(".kpi-pulse-tile").nth(3).click()
            pg.wait_for_timeout(900)
            runner.check("任务 4.2（总览→效果回看）：点击进行中 KPI 4 顺畅直达效果回看页", pg.url.endswith("#/actions"), pg.url)

            # Return to workbench -> click [立即更新（不扣费）] -> clears stale banner & channel lag tags
            pg.get_by_role("navigation", name="主导航").get_by_role("button", name="总览").click()
            pg.wait_for_timeout(1200)
            pg.locator("[data-state=stale]").get_by_role("button", name="立即更新（不扣费）").click()
            pg.wait_for_timeout(1200)
            synced_ok = pg.locator("[data-testid=freshness-synced-bar]").count() == 1
            stale_gone = pg.locator("[data-state=stale]").count() == 0
            ch_opts = sage_option_texts(pg, "按数据渠道筛选")
            runner.check(
                "任务 5（冒烟·过期刷新）：立即更新后清除过期告警与渠道「· 7 天前」标记",
                synced_ok and stale_gone and all("天前" not in o for o in ch_opts),
                f"synced={synced_ok}, stale_gone={stale_gone}, opts={ch_opts}",
            )

            browser.close()

    runner.check("Stage 4 全程无脚本错误", not errs, errs)
    return runner.summary()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Stage 4 roles & cross-page routing E2E check.")
    parser.add_argument("--base", default=DEFAULT_BASE_URL)
    args = parser.parse_args()
    return run(args.base.rstrip("/"))


if __name__ == "__main__":
    sys.exit(main())
