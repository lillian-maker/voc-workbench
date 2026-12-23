#!/usr/bin/env python3
"""Stage 3 Overview closed-loop user journey & defect-clearance browser E2E check:
- Task 1.1: Zero residual bottom error text after visiting empty #/reports or recovering from transient /overview 500
- Task 1.2: Apples-to-apples competitor median on P1 risk cards (10.00% vs 12.50% -> 优于竞品中位 2.5pp; 12.50% vs 12.50% -> 与竞品中位持平) & no duplicate 21d badge
- Task 1.3: Header 38 + 10 -> 40 countable alignment matches card denominator 'X / 40 条可计数样本'
- Task 2: Unified top-right CTA & handoff verbs across Layer 1 (Risk) and Layer 2 (Opportunity)
- Task 3: Full closed-loop handoff, instant 3-place live sync (KPI 4 + Card + Effect Review), server+UI idempotency guard, append-note without duplicate, and Opportunity card handoff
- Task 4: Direct navigation for KPI 4 (0 -> P0 spotlight + toast, >0 -> /actions), KPI 2 (auto-reset filters if needed), and bottom [定位 P0 安全项]
- Task 5: Stale channel lag tags ('· 7 天前' on return/ticket/order, clean on public review) + [立即更新（不扣费）] syncing -> synced -> stale cleared + channel lag cleared
"""

from __future__ import annotations

import argparse
import re
import sys

from playwright.sync_api import sync_playwright

from _common import CheckRunner, DEFAULT_BASE_URL, ensure_repo_on_path, ephemeral_backend, route_api_to

ensure_repo_on_path()
from backend.run_server import seed_demo_database


def run(base_url: str = DEFAULT_BASE_URL) -> int:
    runner = CheckRunner()
    errs = []
    tokens = {
        "tok_s3": {
            "tenant_id": "tenant_ws",
            "workspace_id": "ws_main",
            "user_id": "user_owner",
            "role": "admin",
        }
    }

    with ephemeral_backend(tokens=tokens, setup_db=seed_demo_database) as (ep_origin, _, db):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            pg.on("pageerror", lambda e: errs.append(str(e)))
            route_api_to(pg, ep_origin, bearer_token="tok_s3")

            # ----------------------------------------------------------------
            # Task 1.1: Residual bottom announcement check (route switch + 500 recovery)
            # ----------------------------------------------------------------
            pg.goto(f"{base_url}/#/reports")
            pg.wait_for_timeout(1200)
            pg.get_by_role("navigation", name="主导航").get_by_role("button", name="总览").click()
            pg.wait_for_timeout(1500)
            live_polite = pg.locator("[data-testid=live-polite]").inner_text().strip()
            live_assertive = pg.locator("[data-testid=live-assertive]").inner_text().strip()
            body_text = pg.evaluate("() => document.body.textContent || ''")
            runner.check(
                "漏洞 1.1：从空报告页切回总览后底部无「还没有生成过报告」「读取失败」残留",
                "还没有生成过报告" not in body_text
                and "总览统计读取失败" not in body_text
                and live_polite == ""
                and live_assertive == "",
                f"polite={live_polite!r}, assertive={live_assertive!r}",
            )

            # Simulate transient 500 on /overview then click retry -> assertive clears on recovery
            should_fail = {"active": True}

            def _transient_overview_fail(route):
                if should_fail["active"] and "/api/v1/workbench/overview" in route.request.url:
                    route.fulfill(status=500, content_type="application/json", body='{"error":"transient"}')
                    return
                route.fallback()

            pg.route("**/api/v1/workbench/overview*", _transient_overview_fail)
            pg.reload()
            pg.wait_for_timeout(1200)
            had_err_announce = "总览统计读取失败" in pg.locator("[data-testid=live-assertive]").inner_text()
            should_fail["active"] = False
            pg.get_by_role("button", name="重试").click()
            pg.wait_for_timeout(1400)
            pg.unroute("**/api/v1/workbench/overview*", _transient_overview_fail)
            cleared_after_retry = pg.locator("[data-testid=live-assertive]").inner_text().strip() == ""
            runner.check(
                "漏洞 1.1（恢复态）：接口短暂报错重试成功后，底部 assertive 播报自动清空",
                had_err_announce and cleared_after_retry,
                f"had_err={had_err_announce}, cleared={cleared_after_retry}",
            )

            # ----------------------------------------------------------------
            # Task 1.2 & 1.3: Competitor comparison math & 38/40 alignment
            # ----------------------------------------------------------------
            subtitle = pg.locator(".page-subtitle").first.inner_text()
            runner.check(
                "漏洞 1.3：页头明确写清「已打标可计数 48 / 共 48 条有效声音（已打标：公开评论 38 + 私有声音 10）」",
                "已打标可计数 48 / 共 48 条有效声音（已打标：公开评论 38 + 私有声音 10）" in subtitle,
                subtitle,
            )

            urgent_sec = pg.locator("section", has=pg.locator("#urgent-heading"))
            p0_card = urgent_sec.locator("article").nth(0)
            p1_card1 = urgent_sec.locator("article").nth(1)
            p1_card2 = urgent_sec.locator("article").nth(2)
            p1_c1_text = p1_card1.inner_text()
            p1_c2_text = p1_card2.inner_text()
            runner.check(
                "漏洞 1.2：密封渗漏（公开同口径 7.89% 3/38 vs 竞品中位 12.50%，附全渠道 10.42%）显示「公开评论优于竞品中位 4.6pp」且无重复 21 天上升标签",
                "7.89%" in p1_c1_text
                and "3 / 38 条公开评论" in p1_c1_text
                and "10.42%" in p1_c1_text
                and "5 / 48" in p1_c1_text
                and "竞品公开评论中位 12.50%" in p1_c1_text
                and "公开评论优于竞品中位 4.6pp" in p1_c1_text
                and "差于竞品" not in p1_c1_text
                and "50.0%" not in p1_c1_text
                and "近 21 天上升" not in p1_c1_text
                and "近 21 天环比 +5.94pp" in p1_c1_text,
                p1_c1_text.replace("\n", " ")[:240],
            )
            runner.check(
                "漏洞 1.2：核心功能失效（公开同口径 10.53% 4/38 vs 竞品中位 12.50%，附全渠道 14.58%）显示「公开评论优于竞品中位 2.0pp」同口径自洽",
                "10.53%" in p1_c2_text
                and "4 / 38 条公开评论" in p1_c2_text
                and "14.58%" in p1_c2_text
                and "7 / 48" in p1_c2_text
                and "竞品公开评论中位 12.50%" in p1_c2_text
                and "公开评论优于竞品中位 2.0pp" in p1_c2_text,
                p1_c2_text.replace("\n", " ")[:240],
            )

            # ----------------------------------------------------------------
            # Task 2: Unified CTA layout & verbs across Layer 1 & Layer 2
            # ----------------------------------------------------------------
            opp_sec = pg.locator("section", has=pg.get_by_role("heading", name="2. 值得抓住的机会"))
            opp_card1 = opp_sec.locator("article").first
            p0_cta = p0_card.locator("button.card-link-btn")
            opp1_cta = opp_card1.locator("button.card-link-btn")
            p0_box = p0_card.bounding_box()
            p0_cta_box = p0_cta.bounding_box()
            opp1_box = opp_card1.bounding_box()
            opp1_cta_box = opp1_cta.bounding_box()
            main_text = pg.locator("main").inner_text()
            runner.check(
                "任务 2：第 1 区与第 2 区 CTA 位置统一（均在右上角）且动词统一为「核验并交给专家 →」",
                p0_cta.inner_text().strip() == "核验并交给专家 →"
                and opp1_cta.inner_text().strip() == "核验并交给专家 →"
                and (p0_cta_box["y"] - p0_box["y"]) < 25
                and (opp1_cta_box["y"] - opp1_box["y"]) < 25
                and "查看原话与打包交接" not in main_text
                and "推荐交接：" not in main_text
                and "推荐交给：商品卖点与内容策划专家" in opp_card1.inner_text(),
                f"p0_dy={round(p0_cta_box['y'] - p0_box['y'])}, opp1_dy={round(opp1_cta_box['y'] - opp1_box['y'])}",
            )

            # ----------------------------------------------------------------
            # Task 4: Direct navigation for KPI 4 (0 actions), bottom [定位 P0 安全项], and filter auto-reset
            # ----------------------------------------------------------------
            kpi4 = pg.locator(".kpi-pulse-tile").nth(3)
            kpi4.click()
            pg.wait_for_timeout(350)
            has_spot_kpi4 = "finding-card-spotlight" in (p0_card.get_attribute("class") or "")
            toast_kpi4 = pg.locator(".toast").inner_text() if pg.locator(".toast").count() else ""
            focused_p0 = pg.evaluate(
                "() => document.activeElement?.closest('article')?.getAttribute('data-finding-id') || ''"
            )
            runner.check(
                "任务 4：0 项交接时点击 KPI 4 定位并聚焦 P0 安全卡，并提示发起首次交接",
                has_spot_kpi4 and focused_p0 == p0_card.get_attribute("data-finding-id") and "发起首次交接" in toast_kpi4,
                f"spot={has_spot_kpi4}, focused={focused_p0}, toast={toast_kpi4[:60]}",
            )

            # Filter to order (neutral order note only -> hides P0) -> click KPI 2 -> auto-resets filters & spotlights P0
            pg.get_by_label("按数据渠道筛选").select_option("order")
            pg.wait_for_timeout(900)
            pg.locator(".kpi-pulse-tile").nth(1).click()
            pg.wait_for_timeout(1200)
            channel_val = pg.get_by_label("按数据渠道筛选").input_value()
            has_spot_reset = "finding-card-spotlight" in (urgent_sec.locator("article").first.get_attribute("class") or "")
            runner.check(
                "任务 4：筛选隐藏 P0 时点击 KPI 2 自动重置筛选并聚焦 P0 安全项",
                channel_val == "" and has_spot_reset,
                f"channel={channel_val!r}, spot={has_spot_reset}",
            )

            # Bottom [定位 P0 安全项]
            pg.locator(".overview-effect-empty-bar").get_by_role("button", name="定位 P0 安全项").click()
            pg.wait_for_timeout(350)
            has_spot_btn = "finding-card-spotlight" in (urgent_sec.locator("article").first.get_attribute("class") or "")
            runner.check("任务 4：点击底部「定位 P0 安全项」聚焦 P0 卡片与主 CTA", has_spot_btn)

            # ----------------------------------------------------------------
            # Task 3: Full closed-loop handoff + instant 3-place sync + idempotency guard + opportunity handoff
            # ----------------------------------------------------------------
            p0_card = urgent_sec.locator("article").first
            p0_card.locator("button.card-link-btn").click()
            pg.wait_for_timeout(350)
            pg.locator("[data-testid='drawer-next-handoff-btn']").click()
            pg.wait_for_timeout(200)
            pg.locator("[data-testid='drawer-confirm-handoff-btn']").click()
            pg.wait_for_timeout(1200)

            # Verify instant 3-place sync WITHOUT page reload
            kpi4_after_p0 = pg.locator(".kpi-pulse-tile").nth(3).inner_text()
            p0_after = urgent_sec.locator("article").first
            p0_after_text = p0_after.inner_text()
            eff_after = pg.locator("section[aria-label='口碑效果回看']").inner_text()
            runner.check(
                "任务 3（三处联动）：P0 交接后免刷新同步更新 KPI 4 (+1)、卡片状态与底部效果回看",
                "1 项进行中" in kpi4_after_p0
                and p0_after.get_attribute("data-handoff-state") == "in_progress"
                and "已交接 · 进行中（提交于" in p0_after_text
                and "查看交接进度与原话 →" in p0_after_text
                and "已交给：产品安全与客诉响应专家" in p0_after_text
                and pg.locator(".overview-effect-empty-bar").count() == 0
                and "累计 1 项" in eff_after
                and "电气与过热安全隐患" in eff_after
                and "还没有交给" not in eff_after,
                f"kpi4={kpi4_after_p0.replace(chr(10), ' ')[:80]} | state={p0_after.get_attribute('data-handoff-state')}",
            )

            # Reopen same P0 -> verify idempotency guard & append note without creating duplicate action
            p0_after.locator("button.card-link-btn").click()
            pg.wait_for_timeout(350)
            dlg = pg.get_by_role("dialog")
            dlg_tab1_text = dlg.inner_text()
            has_direct_handoff_btn = dlg.locator("[data-testid='drawer-confirm-handoff-btn'], [data-testid='drawer-next-handoff-btn']").count()
            runner.check(
                "任务 3（防重拦截）：重复打开同一 P0 抽屉立刻展示已交接防重提示并隐藏直接建单按钮",
                "该议题已于" in dlg_tab1_text
                and "交给 产品安全与客诉响应专家（进行中" in dlg_tab1_text
                and has_direct_handoff_btn == 0
                and dlg.get_by_role("button", name="前往效果回看查看进度").count() >= 1,
                dlg_tab1_text.replace("\n", " ")[:180],
            )

            # Append note inside Tab 3 -> no duplicate action created
            dlg.get_by_role("button", name="追加补充说明 / 新原话").first.click()
            pg.wait_for_timeout(300)
            note_text = "补充德站电池充电口发烫原话，建议优先排查温控探头"
            dlg.locator("#cause-note-input").fill(note_text)
            dlg.locator("#drawer-tabpanel").get_by_role("button", name="追加补充说明 / 新原话").click()
            pg.wait_for_timeout(900)
            act_count_after_note = db.fetch_one("SELECT COUNT(*) AS c FROM action_items")["c"]
            snap_note = db.fetch_one("SELECT confirmed_cause_note FROM action_handoff_snapshots LIMIT 1")["confirmed_cause_note"]
            # Check secondary force-reopen requires reason
            dlg.get_by_role("button", name="仍需重新发起新交接单…").click()
            pg.wait_for_timeout(200)
            reopen_disabled_empty = dlg.get_by_role("button", name="确认重新发起交接").is_disabled()
            runner.check(
                "任务 3（追加说明与二次确认）：追加说明写入原交接单（总单数仍为 1），重新建单须填原因",
                act_count_after_note == 1
                and note_text in str(snap_note)
                and "已追加到当前交接单，未重复建单" in dlg.inner_text()
                and reopen_disabled_empty,
                f"actions={act_count_after_note}, reopen_disabled={reopen_disabled_empty}",
            )
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(250)

            # Opportunity Card 1 handoff (verifies Layer 2 full closed loop)
            opp_card1 = opp_sec.locator("article").first
            opp_card1.locator("button.card-link-btn").click()
            pg.wait_for_timeout(350)
            pg.locator("[data-testid='drawer-next-handoff-btn']").click()
            pg.wait_for_timeout(200)
            pg.locator("[data-testid='drawer-confirm-handoff-btn']").click()
            pg.wait_for_timeout(1200)
            kpi4_after_opp = pg.locator(".kpi-pulse-tile").nth(3).inner_text()
            opp1_after = opp_sec.locator("article").first
            opp1_after_text = opp1_after.inner_text()
            eff_after_opp = pg.locator("section[aria-label='口碑效果回看']").inner_text()
            runner.check(
                "任务 2+3（机会卡闭环）：第 2 区机会卡可完整打包交给专家，三处实时同步至 2 项进行中",
                "2 项进行中" in kpi4_after_opp
                and opp1_after.get_attribute("data-handoff-state") == "in_progress"
                and "已交接 · 进行中（提交于" in opp1_after_text
                and "查看交接进度与原话 →" in opp1_after_text
                and "已交给：商品卖点与内容策划专家" in opp1_after_text
                and "累计 2 项" in eff_after_opp
                and "便携性与收纳设计" in eff_after_opp,
                f"kpi4={kpi4_after_opp.replace(chr(10), ' ')[:80]} | state={opp1_after.get_attribute('data-handoff-state')}",
            )

            # Clicking KPI 4 when > 0 actions navigates straight to #/actions
            pg.locator(".kpi-pulse-tile").nth(3).click()
            pg.wait_for_timeout(900)
            runner.check(
                "任务 4：已有进行中交接时点击 KPI 4 直达「效果回看」页",
                pg.url.endswith("#/actions"),
                pg.url,
            )
            pg.get_by_role("navigation", name="主导航").get_by_role("button", name="总览").click()
            pg.wait_for_timeout(1200)

            # ----------------------------------------------------------------
            # Task 5: Stale channel lag tags + [立即更新（不扣费）] full state flow
            # ----------------------------------------------------------------
            ch_before = pg.get_by_label("按数据渠道筛选").locator("option").all_inner_texts()
            review_opt = next((o for o in ch_before if "公开评论" in o), "")
            return_opt = next((o for o in ch_before if "退货原因" in o), "")
            ticket_opt = next((o for o in ch_before if "客服工单" in o), "")
            runner.check(
                "任务 5（过期关联）：滞后渠道标「· 7 天前」，新鲜的公开评论不标滞后",
                "天前" not in review_opt and "天前" in return_opt and "天前" in ticket_opt,
                f"review={review_opt!r}, return={return_opt!r}, ticket={ticket_opt!r}",
            )

            # Slow down refresh by 450ms so we reliably verify intermediate syncing state
            def _delay_refresh(route):
                pg.wait_for_timeout(450)
                route.fallback()

            pg.route("**/api/v1/workbench/freshness/refresh", _delay_refresh)
            stale_bar = pg.locator("[data-state=stale]")
            stale_bar.get_by_role("button", name="立即更新（不扣费）").click()
            pg.wait_for_timeout(150)
            syncing_text = stale_bar.inner_text() if stale_bar.count() else ""
            syncing_btn_disabled = (
                stale_bar.locator("button").first.is_disabled() if stale_bar.count() else False
            )
            pg.wait_for_timeout(1500)
            pg.unroute("**/api/v1/workbench/freshness/refresh", _delay_refresh)

            synced_bar = pg.locator("[data-testid=freshness-synced-bar]")
            synced_text = synced_bar.inner_text() if synced_bar.count() else ""
            stale_gone = pg.locator("[data-state=stale]").count() == 0
            ch_after = pg.get_by_label("按数据渠道筛选").locator("option").all_inner_texts()
            any_lag_after = any("天前" in o for o in ch_after)
            runner.check(
                "任务 5（立即更新流转）：进入同步中禁用态 → 展示「已同步至最新（刚刚更新）」→ 清除过期条与渠道滞后标注",
                "正在同步" in syncing_text
                and "同步中…" in syncing_text
                and syncing_btn_disabled
                and "已同步至最新（刚刚更新）" in synced_text
                and stale_gone
                and not any_lag_after,
                f"syncing={syncing_text.replace(chr(10), ' ')[:70]} | synced={synced_text.replace(chr(10), ' ')[:70]} | ch_after={ch_after}",
            )

            browser.close()

    runner.check("Stage 3 全程无脚本错误", not errs, errs)
    return runner.summary()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Stage 3 closed-loop browser E2E check.")
    parser.add_argument("--base", default=DEFAULT_BASE_URL)
    args = parser.parse_args()
    return run(args.base.rstrip("/"))


if __name__ == "__main__":
    sys.exit(main())
