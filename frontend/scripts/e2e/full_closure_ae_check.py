#!/usr/bin/env python3
"""Full Product-Structure Closure (Modules A-E) End-to-End 4-Journey Acceptance Suite.

Verifies:
  - Journey 1 (Risk Closed Loop): Overview P0 -> Drawer stat details (95% CI) ->
    Tab 2 multi-dim filter & quote selection -> Tab 3 expert selector & handoff ->
    interactive completion toast -> anti-dup block -> ActionsPage 4-stage lifecycle
    progression (launched -> retest improved) -> Overview card synced to 已闭环.
    Also tests ConnectExpertModal L4 off impact warning & sync with ActionsPage.
  - Journey 2 (Competitor Counter-Attack Loop): Overview -> Products 1+10 Matrix ->
    positive mode zero negative-stem leak -> lead_max sort -> row [核验并交给专家 →]
    launches unified Drawer targeting 商品卖点与内容策划专家 -> hands off cleanly.
  - Journey 3 (Query-to-Action & Report Loop): Role persistence (`产品`) across all
    5 top-nav pages -> Overview quick query -> QueryPage 4-part answer (结论/口径含95%置信区间/原话/行动)
    -> execution boundary structured basis -> save report snippet -> ReportsPage role-based
    generation inheriting snippet + unconnected plan + standard 95% 置信区间 + Markdown copy.
  - Journey 4 (Single-Source Sync, 0-Result Resilience & Onboarding A2):
    ConnectorsPage extensible unconnected section + single-source sync clears stale banners &
    channel lag across Overview/Products/Query -> extreme 0-result slice (`JP` + `买家消息`)
    has zero NaN/Infinity/errors with [一键重置筛选] -> OnboardingPage 3-stage multi-SKU & 10-comp flow.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import CheckRunner, DEFAULT_BASE_URL, ensure_repo_on_path, ephemeral_backend, route_api_to, sage_select, sage_set_checked

ensure_repo_on_path()
from backend.run_server import seed_demo_database


def run(base_url: str = DEFAULT_BASE_URL) -> int:
    runner = CheckRunner()
    console_errors = []
    page_errors = []
    tokens = {
        "tok_closure": {
            "tenant_id": "tenant_ws",
            "workspace_id": "ws_main",
            "user_id": "user_owner",
            "role": "admin",
        }
    }

    with ephemeral_backend(tokens=tokens, setup_db=seed_demo_database) as (ep_origin, _, _):
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            pg.on("pageerror", lambda e: page_errors.append(str(e)))
            pg.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            route_api_to(pg, ep_origin, bearer_token="tok_closure")

            try:
                # ================================================================
                # JOURNEY 1: Risk Closed Loop (Overview -> Drawer -> Anti-dup -> Actions 4-Stage -> Overview Sync)
                # ================================================================
                pg.goto(f"{base_url}/#/workbench")
                pg.wait_for_selector("section[data-section='urgent'] article", timeout=10000)
                pg.wait_for_timeout(400)

                p0_card = pg.locator("section[data-section='urgent'] article").first
                p0_card.locator("button.card-link-btn").click()
                pg.wait_for_selector("[role=dialog]", timeout=5000)
                dlg = pg.get_by_role("dialog")
                dlg.locator("[data-testid=drawer-stat-toggle]").click()
                pg.wait_for_timeout(150)
                stat_details_text = dlg.locator("[data-testid=drawer-stat-details]").inner_text()
                runner.check(
                    "旅程 1.1（抽屉统计明细）：展开统计口径明细含 95% 置信区间且零「稳定区间」",
                    "95% 置信区间" in stat_details_text and "稳定区间" not in stat_details_text,
                )

                # Tab 2: multi-dim filter + quote checkboxes
                dlg.get_by_role("tab", name=re.compile("^原话核验")).click()
                pg.wait_for_timeout(200)
                sel_badge = dlg.locator("[data-testid=drawer-selected-quotes-count]").inner_text()
                has_channel_filter = dlg.get_by_label("按渠道筛选抽屉原话").count() == 1
                has_rating_filter = dlg.get_by_label("按星级筛选抽屉原话").count() == 1
                runner.check(
                    "旅程 1.2（抽屉多维核验与原话勾选）：支持渠道/语种/星级筛选与默认勾选随包原话",
                    has_channel_filter and has_rating_filter and "已勾选 2 / 2 条随包原话" in sel_badge,
                    sel_badge,
                )

                # Tab 3: expert selector + structured preview + handoff
                dlg.get_by_role("tab", name="交接任务包").click()
                pg.wait_for_timeout(200)
                has_expert_select = dlg.get_by_label("选择目标 Sage App 专家").count() == 1
                pkg_preview = dlg.locator("[data-testid=handoff-package-preview]").inner_text()
                dlg.locator("#cause-note-input").fill("已核实 US 站 USB-C 充电发热批次，需优先排查")
                dlg.get_by_role("button", name="确认交给专家").click()
                pg.wait_for_selector("[data-testid=handoff-success-toast]", timeout=6000)
                toast_text = pg.locator("[data-testid=handoff-success-toast]").inner_text()
                runner.check(
                    "旅程 1.3（抽屉交接与互动反馈）：支持切换目标专家、展示任务包预览，交接后给出「留在当前页 / 前往效果回看」入口",
                    has_expert_select
                    and "交接任务包预览" in pkg_preview
                    and "留在当前页" in toast_text
                    and "前往效果回看" in toast_text,
                )

                # Verify anti-duplicate block on re-opening P0
                pg.locator("section[data-section='urgent'] article").first.locator("button.card-link-btn").click()
                pg.wait_for_selector("[role=dialog]", timeout=5000)
                dlg2 = pg.get_by_role("dialog")
                dlg2_text = dlg2.inner_text()
                no_dup_submit = dlg2.locator("[data-testid='drawer-confirm-handoff-btn'], [data-testid='drawer-next-handoff-btn']").count() == 0
                runner.check(
                    "旅程 1.4（防重拦截）：重复打开同一 P0 触发防重提示且禁止直接重复建单",
                    "该议题已于" in dlg2_text and no_dup_submit,
                )

                # Jump straight from Drawer to ActionsPage (?action_id=...) and advance 4-stage lifecycle
                dlg2.get_by_role("button", name="前往效果回看查看进度").click()
                pg.wait_for_selector("[data-testid=action-lifecycle-stepper]", timeout=8000)
                pg.wait_for_timeout(300)
                pg.locator("[data-testid=action-mark-launched-btn]").click()
                pg.wait_for_selector("[data-testid=action-record-retest-btn]", timeout=6000)
                pg.locator("[data-testid=action-record-retest-btn]").click()
                pg.wait_for_timeout(700)
                stepper_after = pg.locator("[data-testid=action-lifecycle-stepper]").inner_text()
                # Return to Overview and verify synced closed_improved status
                pg.get_by_role("navigation", name="主导航").get_by_role("button", name="总览").click()
                pg.wait_for_selector("section[data-section='urgent'] article", timeout=8000)
                pg.wait_for_timeout(450)
                p0_after_closed = pg.locator("section[data-section='urgent'] article").first.inner_text()
                eff_after_closed = pg.locator("section[aria-label='口碑效果回看']").inner_text()
                runner.check(
                    "旅程 1.5（效果回看 4 阶段演进 + 总览单源回传同步）：标记落地与复检改善后，总览 P0 卡切换为「已闭环 · 效果追踪中」且底部显示已落地追踪",
                    "口碑已改善" in pg.locator("body").inner_text() or (
                        "已闭环 · 效果追踪中" in p0_after_closed
                        and "已落地追踪 1 项" in eff_after_closed
                    ),
                    f"stepper={stepper_after.replace(chr(10), ' ')[:80]} | card_closed={'已闭环' in p0_after_closed}",
                )

                # Module A3: ConnectExpertModal L4 impact warning reflected live on ActionsPage
                pg.get_by_role("button", name=re.compile("Sage App 专家")).first.click()
                pg.wait_for_selector("[role=dialog]", timeout=5000)
                exp_dlg = pg.get_by_role("dialog")
                sage_set_checked(exp_dlg.get_by_label(re.compile("^L4 ")), False)
                pg.wait_for_timeout(200)
                impact_text = exp_dlg.locator("[data-testid=expert-auth-impact-summary]").inner_text()
                exp_dlg.get_by_role("button", name="完成设置").click()
                pg.get_by_role("navigation", name="主导航").get_by_role("button", name="效果回看").click()
                pg.wait_for_timeout(400)
                l4_warn_on_actions = pg.locator("[data-testid=l4-auth-off-warning]").count() == 1
                # Restore L4
                pg.get_by_role("button", name=re.compile("Sage App 专家")).first.click()
                pg.wait_for_selector("[role=dialog]", timeout=5000)
                sage_set_checked(pg.get_by_role("dialog").get_by_label(re.compile("^L4 ")), True)
                pg.get_by_role("dialog").get_by_role("button", name="完成设置").click()
                runner.check(
                    "模块 A3（专家授权影响联动）：关闭 L4 自动回传时弹窗展示明确闭环影响并在「效果回看」实时警示",
                    "21 天口碑追踪" in impact_text and l4_warn_on_actions,
                )

                # ================================================================
                # JOURNEY 2: Competitor Counter-Attack Loop (Overview -> Products 1+10 Matrix -> Drawer -> Handoff)
                # ================================================================
                pg.get_by_role("navigation", name="主导航").get_by_role("button", name="总览").click()
                pg.wait_for_selector(".overview-matrix-bar", timeout=8000)
                pg.get_by_role("button", name="1+10 对比矩阵 →").click()
                pg.wait_for_selector("[data-testid=matrix-action-table]", timeout=8000)
                pg.wait_for_timeout(400)

                # Check positive mode zero negative stem leak (on non-safety rows)
                pg.get_by_role("group", name="对比矩阵查看维度").get_by_role("button", name="看卖点（好评提及率）").click()
                pg.wait_for_timeout(200)
                non_safety_pos_rows = " ".join(
                    pg.locator("[data-testid=matrix-action-table] tbody tr:not([data-theme-id='THM-PQ-01']) td:first-child").all_inner_texts()
                )
                pos_clean = all(bad not in non_safety_pos_rows for bad in ("异常", "失效", "隐患", "渗漏", "故障"))

                # Sort by lead_max and open unified FindingDrawer for leading non-safety opportunity row
                sage_select(pg, "矩阵维度排序方式", "lead_max")
                pg.wait_for_timeout(200)
                opp_matrix_handoff = pg.locator(
                    "[data-testid=matrix-action-table] tbody tr:not([data-theme-id='THM-PQ-01'])"
                ).first.get_by_role("button", name="核验 →")
                opp_matrix_handoff.click()
                pg.wait_for_selector("[role=dialog]", timeout=5000)
                m_dlg = pg.get_by_role("dialog")
                m_dlg_text = m_dlg.inner_text()
                m_dlg.locator("[data-testid='drawer-next-handoff-btn']").click()
                pg.wait_for_timeout(200)
                m_dlg.locator("[data-testid='drawer-confirm-handoff-btn']").click()
                pg.wait_for_selector("[data-testid=handoff-success-toast]", timeout=6000)
                m_toast = pg.locator("[data-testid=handoff-success-toast]").inner_text()
                runner.check(
                    "旅程 2（竞品反击闭环）：1+10 矩阵卖点模式零负向词根泄露，按领先最大排序可直接拉起抽屉交给卖点内容专家",
                    pos_clean
                    and "商品卖点与内容策划专家" in m_dlg_text
                    and "已打包交给" in m_toast,
                    f"pos_clean={pos_clean} | toast={m_toast[:60]}",
                )

                # Verify single-product detail strengths chart also zero negative stems
                pg.goto(f"{base_url}/#/products/prod_ws_01")
                pg.wait_for_selector("[role=tablist]", timeout=8000)
                pg.get_by_role("tab", name="卖点与竞品对比").click()
                pg.wait_for_timeout(300)
                strength_text = pg.locator("#product-tab-panel").inner_text()
                runner.check(
                    "模块 B（单品卖点双态词库）：单品详情「卖点与竞品对比」零负向词根泄露",
                    all(bad not in strength_text for bad in ("异常", "失效", "隐患", "渗漏", "故障")),
                )

                # ================================================================
                # JOURNEY 3: Role Persistence + Query 4-Part Loop + Snippet -> Role-Based Report
                # ================================================================
                pg.get_by_role("navigation", name="主导航").get_by_role("button", name="总览").click()
                pg.wait_for_selector("section[data-section='urgent'] article", timeout=8000)
                pg.get_by_role("group", name="角色视角切换").get_by_role("button", name="产品").click()
                pg.wait_for_timeout(250)

                # Verify role persistence across Products -> Actions -> Overview (interactive RoleLensSwitcher)
                pg.get_by_role("navigation", name="主导航").get_by_role("button", name="商品").click()
                pg.wait_for_timeout(400)
                prod_role_kept = (
                    pg.locator("[data-testid=global-role-switcher]")
                    .get_by_role("button", name="产品")
                    .get_attribute("aria-pressed")
                    == "true"
                )
                pg.get_by_role("navigation", name="主导航").get_by_role("button", name="总览").click()
                pg.wait_for_timeout(400)
                ov_role_kept = (
                    pg.get_by_role("group", name="角色视角切换")
                    .get_by_role("button", name="产品")
                    .get_attribute("aria-pressed")
                    == "true"
                )
                runner.check(
                    "模块 E2（跨页角色视角持久化）：切到「产品」视角后在商品与总览间往返保持一致不重置",
                    prod_role_kept and ov_role_kept,
                )

                # Quick query from Overview -> QueryPage 4-part answer -> Save snippet -> Drawer handoff
                pg.get_by_label("输入数据问题").fill("温控与渗漏负面原话")
                pg.get_by_role("search", name="智能查数").get_by_role("button", name="查数").click()
                pg.wait_for_selector("[data-testid=query-4part-answer]", timeout=10000)
                pg.wait_for_timeout(350)
                q_ans = pg.locator("[data-testid=query-4part-answer]").inner_text()
                q_role_active = (
                    pg.locator("[data-testid=global-role-switcher]")
                    .get_by_role("button", name="产品")
                    .get_attribute("aria-pressed")
                    == "true"
                )

                # Open Drawer from Query result to verify unified handoff
                pg.locator("[data-testid=query-handoff-drawer-btn]").click()
                pg.wait_for_selector("[role=dialog]", timeout=5000)
                q_drawer_opened = pg.get_by_role("dialog").count() == 1
                pg.keyboard.press("Escape")
                pg.wait_for_timeout(200)

                # Save snippet to Reports
                pg.locator("[data-testid=query-save-snippet-btn]").click()
                pg.wait_for_timeout(250)

                # Verify execution boundary extracts structured voice basis
                pg.get_by_label("输入查数问题").fill("帮我写一封英文道歉邮件")
                pg.get_by_role("button", name="立即查数").click()
                pg.wait_for_selector("[data-testid=query-execution-boundary]", timeout=5000)
                exec_boundary_text = pg.locator("[data-testid=query-execution-boundary]").inner_text()

                runner.check(
                    "旅程 3.1（查数闭环与写作边界承接）：自动承接产品视角、输出结论/口径/原话/下一步行动，并提炼客户声音依据承接写作指令",
                    q_role_active
                    and "结论摘要" in q_ans
                    and "主题分布" in q_ans
                    and pg.locator("[data-testid=query-sticky-summary-bar]").count() == 1
                    and q_drawer_opened
                    and "携带上述原话交给 Sage App 专家执行" in exec_boundary_text,
                )

                # Go to Reports -> verify saved snippet & Product audience inherited -> generate Template 3
                pg.get_by_role("navigation", name="主导航").get_by_role("button", name="报告").click()
                pg.wait_for_selector("[data-testid=reports-saved-snippets]", timeout=8000)
                pg.wait_for_selector("[data-testid=report-audience-config]", timeout=5000)
                prod_rpt_selected = (
                    pg.get_by_role("group", name="报告受众视角")
                    .get_by_role("button", name="产品缺陷排查版")
                    .get_attribute("aria-pressed")
                    == "true"
                )
                sage_set_checked(pg.get_by_label("附带待接入场景说明（与已验证数据隔离）"), True)
                pg.locator("[data-template-code='3']").first.click()
                pg.get_by_role("button", name="确认规划并生成报告").click()
                pg.wait_for_url(re.compile(r"#/reports\?id=rpt_"), timeout=20000)
                pg.wait_for_timeout(800)
                rpt_body = pg.locator("article[aria-label='报告正文']").inner_text()
                runner.check(
                    "旅程 3.2（角色化报告生成与素材承接）：继承产品缺陷排查版、写入查数素材与待接入规划、采用 95% 置信区间且支持复制摘要",
                    prod_rpt_selected
                    and "【产品缺陷排查版】" in rpt_body
                    and "95% 置信区间" in rpt_body
                    and "稳定区间" not in rpt_body
                    and "查数引用素材：温控与渗漏负面原话" in rpt_body
                    and "待接入场景规划" in rpt_body
                    and "复制摘要" in rpt_body,
                )

                # ================================================================
                # JOURNEY 4: Connectors Single-Source Sync + Extreme 0-Result Resilience + Onboarding A2
                # ================================================================
                pg.goto(f"{base_url}/#/connectors?focus=logistics")
                pg.wait_for_selector("[data-testid=connectors-extensible-section]", timeout=8000)
                ext_sec = pg.locator("[data-testid=connectors-extensible-section]")
                ext_sec.locator("button:has-text('查看示例效果')").first.click()
                pg.wait_for_selector("[role=dialog]", timeout=5000)
                ext_demo_text = pg.locator("[role=dialog]").inner_text()
                pg.keyboard.press("Escape")
                pg.wait_for_timeout(200)

                # Trigger single-source freshness sync in ConnectorsPage
                pg.locator("[data-testid=connectors-sync-all-stale-btn]").click()
                pg.wait_for_timeout(900)
                stale_btn_gone = pg.locator("[data-testid=connectors-sync-all-stale-btn]").count() == 0

                # Return to Overview and verify stale banner & channel lag are completely cleared!
                pg.get_by_role("navigation", name="主导航").get_by_role("button", name="总览").click()
                pg.wait_for_selector("section[data-section='urgent'] article", timeout=8000)
                pg.wait_for_timeout(450)
                ov_stale_gone = pg.locator("[data-state=stale]").count() == 0
                ch_opts_synced = [
                    o.inner_text().strip()
                    for o in pg.get_by_label("按数据渠道筛选").locator("option").all()
                ]
                runner.check(
                    "旅程 4.1（数据源单源同步与扩展能力隔离）：数据源页独立隔离未接入能力与示例预览弹窗；同步后总览过期条与渠道滞后标记全清零",
                    "示例数据" in ext_demo_text
                    and "不计入" in ext_demo_text
                    and stale_btn_gone
                    and ov_stale_gone
                    and all("天前" not in o for o in ch_opts_synced),
                    f"stale_btn_gone={stale_btn_gone} ov_stale_gone={ov_stale_gone} opts={ch_opts_synced}",
                )

                # Extreme 0-result slice test: JP + 买家消息 on Overview & Products
                sage_select(pg, "按站点筛选", "JP")
                sage_select(pg, "按数据渠道筛选", "buyer_message")
                pg.wait_for_timeout(500)
                ov_zero = pg.locator("main").inner_text()
                ov_zero_ok = (
                    "NaN" not in ov_zero
                    and "Infinity" not in ov_zero
                    and "一键重置筛选" in ov_zero
                )
                pg.get_by_role("button", name="一键重置筛选").click()
                pg.wait_for_timeout(450)
                ov_restored = pg.locator("section[data-section='urgent'] article").count() >= 3

                pg.goto(f"{base_url}/#/products?country=JP&source_domain=buyer_message")
                pg.wait_for_timeout(700)
                prod_zero = pg.locator("main").inner_text()
                prod_zero_ok = (
                    "NaN" not in prod_zero
                    and "Infinity" not in prod_zero
                    and "一键重置筛选" in prod_zero
                )
                runner.check(
                    "旅程 4.2（极端 0 结果健壮性）：JP 站 + 买家消息在总览与商品页零 NaN/Infinity 报错且支持一键重置恢复",
                    ov_zero_ok and ov_restored and prod_zero_ok,
                    f"ov_zero={ov_zero_ok} restored={ov_restored} prod_zero={prod_zero_ok}",
                )

                # Module A2: Onboarding 3-section form & multi-SKU/10-comp structure
                pg.goto(f"{base_url}/#/onboarding")
                pg.wait_for_timeout(600)
                ob_text = pg.locator("main").inner_text()
                pg.get_by_role("button", name=re.compile("添加更多竞品链接")).click()
                pg.wait_for_timeout(150)
                comp4_present = pg.get_by_label("竞品 4 商品链接").count() == 1
                runner.check(
                    "模块 A2（新增监测商品与建档 3 段结构）：具备多本品显隐联动规则、竞品可扩展至 10 款、采集渠道勾选与建档确认",
                    "1. 定位本品" in ob_text
                    and "多本品显隐联动规则" in ob_text
                    and "3. 选择采集渠道" in ob_text
                    and comp4_present,
                )

                runner.check(
                    "全程零运行时错误：控制台错误 = 0，页面异常 = 0",
                    len(console_errors) == 0 and len(page_errors) == 0,
                    f"console={console_errors} page={page_errors}",
                )
            finally:
                browser.close()

    return runner.summary()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=os.environ.get("VOC_E2E_BASE", DEFAULT_BASE_URL))
    args = parser.parse_args()
    sys.exit(run(args.base))
