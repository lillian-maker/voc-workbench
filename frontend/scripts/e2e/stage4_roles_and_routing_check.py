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

from _common import CheckRunner, DEFAULT_BASE_URL, ensure_repo_on_path, ephemeral_backend, route_api_to

ensure_repo_on_path()
from backend.run_server import seed_demo_database


EXPECTED_PLACEHOLDERS = {
    "老板": "快速问数，如：本月最拖累星级的 3 个问题…",
    "产品": "快速问数，如：温控不准与密封渗漏原话汇总…",
    "品牌": "快速问数，如：德美日三站好评卖点差异…",
    "运营": "快速问数，如：近期一星差评高频词与转化影响…",
    "客服": "快速问数，如：近 30 天发烫客诉与高危工单…",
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
            subtitle = pg.locator(".page-subtitle").first.inner_text()
            runner.check(
                "任务 1.1：页头说明更新为「安全项始终置顶 · 切换视角将自动调整关注重点与信息粒度」",
                "安全项始终置顶 · 切换视角将自动调整关注重点与信息粒度" in subtitle,
                subtitle,
            )

            role_group = pg.get_by_role("group", name="角色视角切换")
            urgent_sec = pg.locator("section[data-section='urgent']")
            opp_sec = pg.locator("section[data-section='opportunity']")
            kpi_nps = pg.locator(".kpi-pulse-tile", has_text="综合估算 NPS").first
            q_input = pg.get_by_label("输入数据问题")

            # Boss (default)
            boss_summary = pg.locator("[data-testid=role-focus-summary]").inner_text()
            boss_kpi_nps = kpi_nps.inner_text()
            boss_p0_text = urgent_sec.locator("article").first.inner_text()
            boss_opp_count = opp_sec.locator("article").count()
            boss_ph = q_input.get_attribute("placeholder")
            boss_notes = [
                re.search(r"\[老板建议\]\s*(.+)", card.inner_text()).group(1).strip()
                for card in pg.locator("article.finding-card-compact").all()
                if re.search(r"\[老板建议\]\s*(.+)", card.inner_text())
            ]
            runner.check(
                "任务 1（老板视角）：隐藏 KPI 3 与卡片 95% 置信区间、机会默认 2 张、建议各异且占位词精准",
                "老板视角" in boss_summary
                and "95% 置信区间" not in boss_kpi_nps
                and "竞品中位" in boss_kpi_nps
                and "95% 置信区间" not in boss_p0_text
                and boss_opp_count == 2
                and boss_ph == EXPECTED_PLACEHOLDERS["老板"]
                and len(boss_notes) == len(set(boss_notes)) >= 5,
                f"opp={boss_opp_count}, unique_notes={len(set(boss_notes))}/{len(boss_notes)}, ph={boss_ph}",
            )

            # Product lens
            role_group.get_by_role("button", name="产品").click()
            pg.wait_for_timeout(350)
            prod_summary = pg.locator("[data-testid=role-focus-summary]").inner_text()
            prod_kpi_stat = pg.locator(".kpi-pulse-tile", has_text="可计数样本与统计口径").first.inner_text()
            prod_cards = urgent_sec.locator("article")
            prod_p0_h3 = prod_cards.nth(0).locator("h3").inner_text().strip()
            prod_p1_h3 = prod_cards.nth(1).locator("h3").inner_text().strip()
            prod_p1_text = prod_cards.nth(1).inner_text()
            prod_ph = q_input.get_attribute("placeholder")
            runner.check(
                "任务 1（产品视角）：P0 仍置顶 + 硬件故障优先 + 显式展开 95% 置信区间与样本分母拆解",
                "产品视角" in prod_summary
                and "95% 置信区间" in prod_kpi_stat
                and "95% 置信区间" in prod_p1_text
                and "38 公开评论 + 2 退货/消息" in prod_p1_text
                and prod_p0_h3 == "电气与过热安全隐患"
                and prod_p1_h3 == "核心功能失效与故障"
                and prod_ph == EXPECTED_PLACEHOLDERS["产品"],
                f"p0={prod_p0_h3}, p1={prod_p1_h3}, kpi={prod_kpi_stat.replace(chr(10), ' ')[:80]}",
            )

            # Brand lens (P0 pinned top + promoted opportunities all 3 expanded!)
            role_group.get_by_role("button", name="品牌").click()
            pg.wait_for_timeout(400)
            brand_summary = pg.locator("[data-testid=role-focus-summary]").inner_text()
            brand_opp_count = opp_sec.locator("article").count()
            brand_opp_head = opp_sec.locator(".section-heading").inner_text()
            brand_ph = q_input.get_attribute("placeholder")
            brand_p0_h3 = pg.locator("section[data-section='p0-pin'] article h3").first.inner_text().strip()
            brand_notes = [
                re.search(r"\[品牌建议\]\s*(.+)", card.inner_text()).group(1).strip()
                for card in opp_sec.locator("article").all()
                if re.search(r"\[品牌建议\]\s*(.+)", card.inner_text())
            ]
            runner.check(
                "任务 1（品牌视角）：P0 单独置顶 + 卖点机会区上移全展开 3 项 + 3 张机会卡建议无重复",
                "品牌视角" in brand_summary
                and brand_opp_count == 3
                and "品牌主推位 · 已全部展开" in brand_opp_head
                and "95% 置信区间" not in kpi_nps.inner_text()
                and brand_p0_h3 == "电气与过热安全隐患"
                and brand_ph == EXPECTED_PLACEHOLDERS["品牌"]
                and len(brand_notes) == len(set(brand_notes)) == 3,
                f"opp={brand_opp_count}, notes={len(set(brand_notes))}",
            )

            # Ops lens
            role_group.get_by_role("button", name="运营").click()
            pg.wait_for_timeout(350)
            ops_summary = pg.locator("[data-testid=role-focus-summary]").inner_text()
            ops_kpi1 = pg.locator(".kpi-pulse-tile").nth(0).inner_text()
            ops_vine_focus = pg.locator(".slice-vine-toggle--focus").count() == 1
            ops_ph = q_input.get_attribute("placeholder")
            runner.check(
                "任务 1（运营视角）：突出近 30 天星级波动、高亮 Vine 过滤开关与专属问数占位词",
                "运营视角" in ops_summary
                and "本品综合星级波动" in ops_kpi1
                and ops_vine_focus
                and ops_ph == EXPECTED_PLACEHOLDERS["运营"],
                f"kpi1={ops_kpi1.replace(chr(10), ' ')[:70]}, vine_focus={ops_vine_focus}",
            )

            # CS lens
            role_group.get_by_role("button", name="客服").click()
            pg.wait_for_timeout(350)
            cs_summary = pg.locator("[data-testid=role-focus-summary]").inner_text()
            cs_p0_card = urgent_sec.locator("article").first
            cs_lang_highlighted = cs_p0_card.locator(".badge-info", has_text="US · 英语").count() == 1
            cs_date_badge = "最近：2026-12-10" in cs_p0_card.inner_text()
            cs_ph = q_input.get_attribute("placeholder")
            runner.check(
                "任务 1（客服视角）：提示优先关注工单滞后、高亮语种覆盖与最近反馈日期",
                "客服视角" in cs_summary
                and "优先关注退货原因 / 客服工单 / 买家消息" in cs_summary
                and cs_lang_highlighted
                and cs_date_badge
                and cs_ph == EXPECTED_PLACEHOLDERS["客服"],
                f"lang_hi={cs_lang_highlighted}, date_badge={cs_date_badge}",
            )

            # Return to Boss lens
            role_group.get_by_role("button", name="老板").click()
            pg.wait_for_timeout(300)

            # ----------------------------------------------------------------
            # Task 2: Competitor-lead summary bar mathematical rigor
            # ----------------------------------------------------------------
            matrix_strip = pg.locator(".overview-matrix-strip").inner_text()
            runner.check(
                "任务 2：竞品领先条同口径数学自洽（本品负面 0.0% vs 10 款竞品中位 66.7%，领先约 66.7pp）",
                "本品该主题负面占比 0.0%" in matrix_strip
                and "10 款竞品中位 66.7%" in matrix_strip
                and "领先约 66.7pp" in matrix_strip,
                matrix_strip.replace("\n", " "),
            )

            # ----------------------------------------------------------------
            # Task 3: Filter active-state feedback, Vine toggle & stale-channel context bar
            # ----------------------------------------------------------------
            pg.get_by_label("按站点筛选").select_option("DE")
            pg.wait_for_timeout(800)
            hit_summary = pg.locator("[data-testid=slice-hit-summary]").inner_text()
            has_reset = pg.get_by_role("button", name="重置筛选").count() == 1
            runner.check(
                "任务 3.1：切换站点筛选后动态显示命中范围摘要与「重置筛选」按钮",
                "当前筛选命中：" in hit_summary and "条样本" in hit_summary and "项发现" in hit_summary and has_reset,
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
            vine_cb.uncheck()
            pg.wait_for_timeout(600)
            vine_unchecked_text = pg.locator(".slice-vine-toggle").inner_text()
            runner.check(
                "任务 3.3：Vine 开关默认已勾选排除，取消勾选后清晰显示已纳入并触发命中摘要与重置",
                "已纳入 0 条 Vine" in vine_unchecked_text
                and pg.locator("[data-testid=slice-hit-summary]").count() == 1,
                vine_unchecked_text,
            )
            pg.get_by_role("button", name="重置筛选").click()
            pg.wait_for_timeout(600)

            # Selecting stale channel triggers contextual sync reminder
            pg.get_by_label("按数据渠道筛选").select_option("service_ticket")
            pg.wait_for_timeout(700)
            stale_ctx = pg.locator("[data-testid=stale-channel-context]")
            stale_ctx_text = stale_ctx.inner_text() if stale_ctx.count() else ""
            runner.check(
                "任务 3.2：选中滞后渠道「客服工单」时展示上下文滞后提示与一键同步入口",
                bool(re.search(r"当前所选渠道「客服工单」数据更新于 \d+ 天前", stale_ctx_text))
                and "点此立即同步最新工单" in stale_ctx_text,
                stale_ctx_text.replace("\n", " "),
            )
            pg.get_by_role("button", name="重置筛选").click()
            pg.wait_for_timeout(600)

            # ----------------------------------------------------------------
            # Task 4.2: All 5 Cross-Page Context Pass-Through Routes
            # ----------------------------------------------------------------
            # Route 1: Overview -> Single product detail carrying active filters (DE + 30d)
            pg.get_by_label("按时间窗筛选").select_option("30")
            pg.wait_for_timeout(400)
            pg.get_by_label("按站点筛选").select_option("DE")
            pg.wait_for_timeout(600)
            pg.locator(".kpi-pulse-tile").nth(0).click()
            pg.wait_for_timeout(1200)
            prod_detail_url = pg.url
            prod_detail_text = pg.locator("main").inner_text()
            prod_country_val = pg.get_by_label("按站点筛选").input_value()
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
            pg.get_by_role("button", name="查看 1+10 竞品对比矩阵 →").click()
            pg.wait_for_timeout(1200)
            mat_url = pg.url
            mat_spot = "finding-card-spotlight" in (pg.locator("#competitor-matrix-section").get_attribute("class") or "")
            runner.check(
                "任务 4.2（总览→竞品矩阵）：直达商品页 1+10 竞品对比矩阵区块并高亮定位",
                "#/products?section=matrix" in mat_url and mat_spot,
                f"url={mat_url}, spotlight={mat_spot}",
            )

            # Route 3: Overview -> Query carrying q + role + country and auto-running live query
            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1200)
            pg.get_by_role("group", name="角色视角切换").get_by_role("button", name="品牌").click()
            pg.wait_for_timeout(400)
            pg.get_by_label("按站点筛选").select_option("DE")
            pg.wait_for_timeout(600)
            pg.get_by_label("输入数据问题").fill("德站口碑原话")
            pg.get_by_label("输入数据问题").press("Enter")
            pg.wait_for_timeout(1600)
            q_url = pg.url
            q_ctx = pg.locator("[data-testid=query-inherited-context]").inner_text() if pg.locator("[data-testid=query-inherited-context]").count() else ""
            q_main = pg.locator("main").inner_text()
            runner.check(
                "任务 4.2（总览→查数）：透传提问词、品牌视角与 DE 站点并自动查数返回结果",
                "#/workbench/new?" in q_url
                and "country=DE" in q_url
                and "品牌视角" in q_ctx
                and "DE 站" in q_ctx
                and pg.get_by_label("按站点筛选").input_value() == "DE"
                and "即时查数结果" in q_main,
                f"ctx={q_ctx} | url={q_url}",
            )

            # Route 4: Overview Section 3 -> Connectors with ?focus=logistics
            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1200)
            sec3 = pg.locator("section", has=pg.get_by_role("heading", name="3. 可扩展监测场景（待接入）"))
            sec3.get_by_role("button", name=re.compile("物流与包装破损")).click()
            pg.wait_for_timeout(1200)
            conn_url = pg.url
            conn_callout = pg.locator("[data-testid=connectors-focus-callout]").inner_text() if pg.locator("[data-testid=connectors-focus-callout]").count() else ""
            runner.check(
                "任务 4.2（总览→数据源与设置）：带 focus=logistics 定位待接入物流模块",
                conn_url.endswith("#/connectors?focus=logistics") and "物流与包装破损" in conn_callout,
                f"url={conn_url} | callout={conn_callout[:70]}",
            )

            # ----------------------------------------------------------------
            # Task 5: End-to-End Closed-Loop Smoke Check (Handoff + Sync + Dedupe + Refresh)
            # ----------------------------------------------------------------
            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1200)
            # Active role now persists across routes (Module E2); return explicitly to Boss lens for KPI 4 smoke check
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
                "任务 5（冒烟·三处联动）：P0 交接后 KPI 4、卡片与底部回看同步更新",
                "1 项进行中" in kpi4_text
                and "已交接 · 进行中（提交于" in p0_after
                and "查看交接进度与原话 →" in p0_after
                and "累计 1 项" in eff_text,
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
            ch_opts = pg.get_by_label("按数据渠道筛选").locator("option").all_inner_texts()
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
