#!/usr/bin/env python3
"""Final Pre-Reskin Site-Wide Seal Verification Suite (5 End-to-End Acceptance Areas).

Covers all 5 verification mandates:
  1. Arithmetic & Caliber Closure across 5 surfaces (Overview, Products, Single-Product Tab 4,
     Actions, Reports): countable samples=48, NPS=-30.0 (35.0% - 65.0% vs comp median -12.5),
     Leakage 10.4% vs 12.5% (lead 2.1pp), Battery polarized (3 pos / 3 neg).
  2. P0 Safety Always Pinned #1 (incl. Zendesk overheating ticket v_zd_01): Overview, 1+10 Matrix,
     Single-Product Tab 1 & Tab 3, Query.
  3. Core Cross-Page Closed Loops:
     - Single-Product -> FindingDrawer preview/dynamic placeholder -> Handoff -> Anti-dup -> Actions
     - Query (own default, NL chip sync, <10 no-% chart, snippet save) -> Reports (blocked #8 gated,
       checked snippet import, ready #3 generation)
     - Connectors (5+5 private pillars, priority sort, zero leaked text) -> 1-click sync -> 0 stale tags
     - ConnectExpertModal L1-L4 off-impact + 2-step revoke + Global RoleLensSwitcher persistence
  4. Site-Wide Forbidden Engineering Copy Scan: 0 hits across all live rendered pages.
  5. Extreme-State & Layout Guards: 0-hit filter no NaN/Infinity%, 0 console/page errors,
     Single-Product breadcrumb strictly below sticky top navigation bar.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import List

from playwright.sync_api import sync_playwright

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import CheckRunner, DEFAULT_BASE_URL, ensure_repo_on_path, ephemeral_backend, route_api_to

ensure_repo_on_path()
from backend.run_server import seed_demo_database

FORBIDDEN_RENDERED_COPY = [
    "自动采用正向卖点名",
    "不可关闭说明",
    "每次回答强制输出",
    "4 段可行动结论",
    "共用同一数据源",
    "严格复用总览",
    "稳定区间",
    "整体正向指数",
    "对照竞品均值",
    "商品运营与详情页专家",
    "▶",
    "暂无数据：还没有上传过文件",
    "公开评分估算口径",
    "只读订单、退货与履约",
    "接入物流/退货明细后自动监测",
    "待交给 App",
    "若顶部提示数据滞后",
    "数据过期：数据更新于",
]


def _scan_forbidden(page_name: str, text: str, hits: List[str]) -> None:
    for term in FORBIDDEN_RENDERED_COPY:
        if term in text:
            hits.append(f"{page_name} matched '{term}'")


def run(base_url: str = DEFAULT_BASE_URL, screenshots_dir: str = "") -> int:
    runner = CheckRunner()
    console_errors: List[str] = []
    page_errors: List[str] = []
    forbidden_hits: List[str] = []
    shot_dir = Path(screenshots_dir) if screenshots_dir else None
    if shot_dir:
        shot_dir.mkdir(parents=True, exist_ok=True)

    def snap(pg, name: str) -> None:
        if shot_dir:
            pg.screenshot(path=str(shot_dir / f"{name}.png"), full_page=True)

    tokens = {
        "tok_seal": {
            "tenant_id": "tenant_ws",
            "workspace_id": "ws_main",
            "user_id": "user_owner",
            "role": "admin",
        }
    }

    with ephemeral_backend(tokens=tokens, setup_db=seed_demo_database) as (ep_origin, _, _db):
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            pg.on("pageerror", lambda e: page_errors.append(str(e)))
            pg.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            route_api_to(pg, ep_origin, bearer_token="tok_seal")

            try:
                # =====================================================================
                # 1. OVERVIEW (#/workbench)
                # =====================================================================
                pg.goto(f"{base_url}/#/workbench")
                pg.wait_for_selector("section[data-section='urgent'] article", timeout=10000)
                pg.wait_for_timeout(350)
                ov_text = pg.locator("body").inner_text()
                _scan_forbidden("overview", ov_text, forbidden_hits)

                # Verify quick query placeholder <= 15 chars & concise
                ov_ph = pg.locator("input[aria-label='输入数据问题']").get_attribute("placeholder") or ""
                p0_first_title = pg.locator("section[data-section='urgent'] article").first.inner_text()
                runner.check(
                    "1.1 总览口径与 P0 置顶：48 条全渠道参考、NPS -30.0（竞品中位 -12.5）、P0 含 2/48、快速问数精简、扩展能力入口直达数据源",
                    "本品 1 款" in ov_text
                    and "-30.0" in ov_text
                    and "-18.8" not in ov_text
                    and "-12.5" in ov_text
                    and "电气与过热安全隐患" in p0_first_title
                    and "2/48" in p0_first_title
                    and "扩展能力" in ov_text
                    and len(ov_ph) <= 16,
                    f"placeholder='{ov_ph}' | p0={p0_first_title[:120]!r}",
                )
                snap(pg, "01_overview")

                # =====================================================================
                # 1b. REPORTS COLD START (0 snippets, default #3, Template #5 partial, no time conflict)
                # =====================================================================
                pg.goto(f"{base_url}/#/reports")
                pg.wait_for_selector("[data-testid=report-template-workspace]", timeout=10000)
                pg.wait_for_timeout(300)
                rep_cold_text = pg.locator("body").inner_text()
                _scan_forbidden("reports_cold", rep_cold_text, forbidden_hits)
                tpl5_card_text = pg.locator("[data-template-code='5']").inner_text()
                snippet_slot_text = pg.locator("[data-testid=reports-saved-snippets]").inner_text()
                ws_text = pg.locator("[data-testid=report-template-workspace]").inner_text()
                tier_text = pg.locator("[data-testid=report-tier-selector]").inner_text()
                runner.check(
                    "补丁 #6 报告冷启动工作台：默认选中首位推荐报告 #3、补回查数素材池(0条+跳转按钮)、消除时间窗与30/90/180天冲突、#5 归为部分维度待接入",
                    "月度 NPS 与竞品对标报告" in ws_text
                    and "已存查数素材（0 条）" in snippet_slot_text
                    and "去查数收集素材" in snippet_slot_text
                    and "近 30 天" not in tier_text
                    and "近 90 天" not in tier_text
                    and "近 180 天" not in tier_text
                    and "上限 2,000 条样本" in tier_text
                    and "部分维度待接入" in tpl5_card_text,
                    f"ws={ws_text[:100]!r} tier={tier_text!r} tpl5={tpl5_card_text[:100]!r}",
                )
                snap(pg, "01b_reports_cold_start")

                # =====================================================================
                # 2. PRODUCTS LIST & 1+10 MATRIX (#/products)
                # =====================================================================
                pg.goto(f"{base_url}/#/products")
                pg.wait_for_selector("[data-testid=products-health-ranking-table]", timeout=10000)
                pg.wait_for_timeout(350)
                prod_text = pg.locator("body").inner_text()
                _scan_forbidden("products", prod_text, forbidden_hits)

                # Health ranking sorted DESC & own product ranked #11/11 with P0 badge
                rank_rows = pg.locator("[data-testid=products-health-ranking-table] tbody tr")
                first_row_text = rank_rows.first.inner_text()
                own_row_text = pg.locator("tr[data-product-id='prod_ws_01']").inner_text()
                health_scores = [
                    float(m.group(1))
                    for i in range(rank_rows.count())
                    if (m := re.search(r"\b(\d+\.\d)\b", rank_rows.nth(i).locator("td").nth(2).inner_text()))
                ]
                is_desc = health_scores == sorted(health_scores, reverse=True) and len(health_scores) == 11

                # 1+10 Matrix (now in 2nd tab per Wireframe 02)
                pg.get_by_role("tab", name="1+10 竞品矩阵").click()
                pg.wait_for_selector("[data-testid=matrix-action-table]", timeout=8000)
                pg.wait_for_timeout(250)
                matrix_rows = pg.locator("[data-testid=matrix-action-table] tbody tr")
                m_row1 = matrix_rows.first.inner_text()
                leak_row = pg.locator("[data-testid=matrix-action-table] tr[data-theme-id='THM-PQ-10']").inner_text()
                batt_row = pg.locator("[data-testid=matrix-action-table] tr[data-theme-id='THM-PQ-07']").inner_text()
                comp_detail_collapsed = pg.locator("[data-testid=matrix-comp-detail-table]").count() == 0

                runner.check(
                    "1.2 + 2.1 商品排行与 1+10 矩阵：健康分降序 11 款、本品公开评论公平定名、P0 置顶第 1 行、公开评论同口径渗漏低于竞品 4.6pp（较好）、电池标两极分化、明细表默认折叠去重",
                    is_desc
                    and "本品" in own_row_text
                    and "安全预警" in own_row_text
                    and "-30.0" in own_row_text
                    and "电气与过热安全隐患" in m_row1
                    and "2.6%" in m_row1
                    and "低于" in leak_row
                    and "4.6pp" in leak_row
                    and "较好" in leak_row
                    and "两极分化" in batt_row
                    and comp_detail_collapsed,
                    f"desc={is_desc} first={first_row_text[:50]!r} m1={m_row1[:60]!r} leak={leak_row[:80]!r}",
                )
                snap(pg, "02_products")

                # Global Role Switcher test: switch to 产品 on #/products, verify persistence across navigation
                pg.locator("[data-testid=global-role-switcher]").get_by_role("button", name="产品").click()
                pg.wait_for_timeout(150)

                # Switch back to 健康排行 tab and click into single product detail
                pg.get_by_role("tab", name="健康排行").click()
                pg.wait_for_timeout(200)
                pg.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                pg.wait_for_timeout(150)
                pg.locator("tr[data-product-id='prod_ws_01']").get_by_role("button", name=re.compile("详情")).click()
                pg.wait_for_selector("[data-testid=product-detail-page]", timeout=10000)
                pg.wait_for_timeout(350)

                # =====================================================================
                # 3. SINGLE-PRODUCT DETAIL (4 TABS + BREADCRUMB LAYOUT GUARD)
                # =====================================================================
                nav_box = pg.locator("header.top-nav").bounding_box()
                bc_box = pg.locator("[data-testid=product-detail-breadcrumb]").bounding_box()
                breadcrumb_clear = bool(nav_box and bc_box and bc_box["y"] >= nav_box["y"] + nav_box["height"] - 1)
                role_persisted_on_detail = (
                    pg.locator("[data-testid=global-role-switcher]")
                    .get_by_role("button", name="产品")
                    .get_attribute("aria-pressed")
                    == "true"
                )
                # Switch back to 老板 for canonical checks
                pg.locator("[data-testid=global-role-switcher]").get_by_role("button", name="老板").click()
                pg.wait_for_timeout(150)

                detail_tab1_text = pg.locator("body").inner_text()
                _scan_forbidden("detail_tab1", detail_tab1_text, forbidden_hits)
                issue_row1 = pg.locator("[data-testid=detail-issues-table] tbody tr").first.inner_text()
                batt_issue_row = pg.locator("[data-testid=detail-issues-table] tr[data-theme-id='THM-PQ-07']").inner_text()
                # Own-product channel filter must show 公开评论 (38), NOT 158
                channel_opts = " ".join(pg.locator("select[aria-label='按数据渠道筛选'] option").all_inner_texts())
                # Patch Bug #2: Verify right table 4th column [行动] has zero horizontal clipping
                tab1_clip = pg.evaluate("""() => {
                    const wrap = document.querySelector('[data-testid="detail-issues-table-wrap"]');
                    const tbl = document.querySelector('[data-testid="detail-issues-table"]');
                    const btn = document.querySelector('[data-testid="detail-issue-handoff-THM-PQ-01"]');
                    const card = wrap ? wrap.closest('.card') : null;
                    if (!wrap || !tbl || !btn || !card) return { ok: false, reason: 'missing' };
                    const wRect = wrap.getBoundingClientRect();
                    const bRect = btn.getBoundingClientRect();
                    const cRect = card.getBoundingClientRect();
                    return {
                        ok: tbl.scrollWidth <= wrap.clientWidth + 1 && bRect.right <= cRect.right - 1 && bRect.right <= wRect.right + 1,
                        scrollWidth: tbl.scrollWidth,
                        clientWidth: wrap.clientWidth,
                        btnRight: Math.round(bRect.right),
                        cardRight: Math.round(cRect.right),
                    };
                }""")
                runner.check(
                    "2.2 + 5.3 + 补丁 #2 单品公共头与 Tab 1：面包屑不被压盖、视角保持、渠道仅本品(38)、P0 置顶、第 4 列行动按钮完整无裁切",
                    breadcrumb_clear
                    and role_persisted_on_detail
                    and "公开评论 (38)" in channel_opts
                    and "(158)" not in channel_opts
                    and bool(re.search(r"第 \d+\s*/\s*11 名", detail_tab1_text))
                    and "4 条" in detail_tab1_text
                    and "电气与过热安全隐患" in issue_row1
                    and "P0" in issue_row1
                    and "核验并交给专家" in issue_row1
                    and "两极分化" in batt_issue_row
                    and bool(tab1_clip and tab1_clip.get("ok")),
                    f"bc={bc_box} nav={nav_box} clip={tab1_clip} row1={issue_row1[:80]!r} batt={batt_issue_row[:80]!r}",
                )
                snap(pg, "03_product_detail_tab1")

                # Patch Bug #1 + Item #4: Competitor Detail Page (#/products/prod_comp_06)
                pg.goto(f"{base_url}/#/products/prod_comp_06")
                pg.wait_for_selector("[data-testid=product-detail-page]", timeout=10000)
                pg.wait_for_timeout(300)
                comp_text = pg.locator("body").inner_text()
                _scan_forbidden("competitor_detail", comp_text, forbidden_hits)
                comp_naked_zero = pg.evaluate("""() => {
                    const strips = Array.from(document.querySelectorAll('.tuple-strip'));
                    for (const s of strips) {
                        for (const n of Array.from(s.childNodes)) {
                            if (n.nodeType === 3 && n.textContent && n.textContent.trim() === '0') {
                                return true;
                            }
                        }
                    }
                    return false;
                }""")
                comp_tab1_clip = pg.evaluate("""() => {
                    const wrap = document.querySelector('[data-testid="detail-issues-table-wrap"]');
                    const tbl = document.querySelector('[data-testid="detail-issues-table"]');
                    if (!wrap || !tbl) return true;
                    return tbl.scrollWidth <= wrap.clientWidth + 1;
                }""")
                pg.get_by_role("tab", name="口碑与履约").click()
                pg.wait_for_timeout(200)
                comp_tab4_text = pg.locator("#product-tab-panel").inner_text()
                snap(pg, "03b_competitor_detail_tab4")
                pg.get_by_role("tab", name="健康与问题诊断").click()
                pg.wait_for_timeout(150)
                snap(pg, "03c_competitor_detail_tab1")
                runner.check(
                    "补丁 #1 + #4 竞品详情页隔离：无裸字符 0 泄漏、无本品工单过期条、切换为竞品拆解视角与话术、主题内浓度闭合(66.7% 2/3)、右表无裁切",
                    (not comp_naked_zero)
                    and bool(comp_tab1_clip)
                    and "竞品" in comp_text
                    and "12" in comp_text
                    and "竞品短板与反击切入点" in comp_text
                    and "主题内负面浓度 66.7%（2/3）" in comp_text
                    and "看竞品原话" in comp_text
                    and "高优修补" not in comp_text
                    and "立刻更新（不扣费）" not in comp_text
                    and "核验并交给专家" not in comp_text
                    and "竞品仅监测公开评论" in comp_tab4_text,
                    f"naked_zero={comp_naked_zero} clip={comp_tab1_clip}",
                )

                # Return to own product detail for Tabs 2-4 & Journey A
                pg.goto(f"{base_url}/#/products/prod_ws_01")
                pg.wait_for_selector("[data-testid=product-detail-page]", timeout=10000)
                pg.wait_for_timeout(250)

                # Tab 2: 卖点与竞品对比
                pg.get_by_role("tab", name="卖点与竞品对比").click()
                pg.wait_for_selector("[data-testid=detail-strengths-table]", timeout=5000)
                pg.wait_for_timeout(200)
                tab2_text = pg.locator("body").inner_text()
                _scan_forbidden("detail_tab2", tab2_text, forbidden_hits)
                runner.check(
                    "1.3 单品 Tab 2（卖点与竞品对比）：卖点维度级竞品对照、电池标注「两极分化（3 好评 / 3 差评）」、直达 1+10 排行链接、零工程词与零 ▶",
                    "两极分化（3 好 / 3 差）" in tab2_text
                    and "便携性与收纳设计" in tab2_text
                    and "查看 1+10 健康与星级排行 →" in tab2_text
                    and "竞品中位" in tab2_text
                    and "▶" not in tab2_text,
                    tab2_text[:220],
                )
                snap(pg, "04_product_detail_tab2")

                # Tab 3: 原话明细库 (Check Zendesk hot ticket classified as P0 & 5-star positive has NO negative stem!)
                pg.get_by_role("tab", name="原话明细库").click()
                pg.wait_for_selector("[data-testid=detail-quote-hit-count]", timeout=5000)
                pg.wait_for_timeout(200)
                tab3_text = pg.locator("body").inner_text()
                _scan_forbidden("detail_tab3", tab3_text, forbidden_hits)

                # Search for the Zendesk overheating ticket
                pg.locator("input[aria-label='按关键词检索原话']").fill("charging port gets hot")
                pg.wait_for_timeout(200)
                hot_hit_text = pg.locator("body").inner_text()
                hot_classified_p0 = (
                    "共命中 1 / 48 条原话" in hot_hit_text
                    and "P0 安全" in hot_hit_text
                    and "电气与过热安全隐患" in hot_hit_text
                    and "退货原因 退货原因" not in hot_hit_text
                    and "客服工单 客服工单" not in hot_hit_text
                )
                pg.locator("input[aria-label='按关键词检索原话']").fill("")

                # Filter to 5-star reviews: verify ZERO negative stems like 电池续航与充电异常
                pg.locator("select[aria-label='按星级筛选单品原话']").select_option("5")
                pg.wait_for_timeout(200)
                five_star_text = pg.locator("#product-tab-panel").inner_text()
                no_neg_on_5star = "电池续航与充电异常" not in five_star_text and "电池续航与充电表现" in five_star_text
                pg.locator("select[aria-label='按星级筛选单品原话']").select_option("")

                runner.check(
                    "2.3 + 4.1 单品 Tab 3（原话明细库）：48 条全归类、Zendesk 充电口发烫命中 P0 安全、5★ 好评采用正向卖点名无负向词根",
                    "全渠道已完整归类" in tab3_text and hot_classified_p0 and no_neg_on_5star,
                    f"hot_p0={hot_classified_p0}, no_neg_5star={no_neg_on_5star}",
                )
                snap(pg, "05_product_detail_tab3")

                # Tab 4: 口碑与履约 (NPS arithmetic closure + 4-star 0-width bar + click star jump)
                pg.get_by_role("tab", name="口碑与履约").click()
                pg.wait_for_selector("[data-testid=detail-nps-card]", timeout=5000)
                pg.wait_for_timeout(200)
                tab4_text = pg.locator("body").inner_text()
                _scan_forbidden("detail_tab4", tab4_text, forbidden_hits)
                # Check 4-star SVG bar renders zero filled rect (only track rect exists)
                four_star_zero_bar = pg.evaluate("""() => {
                    const texts = Array.from(document.querySelectorAll('svg text'));
                    const four = texts.find(el => el.textContent && el.textContent.trim() === '4 星');
                    if (!four) return false;
                    const g = four.closest('g');
                    const rects = g ? Array.from(g.querySelectorAll('rect')) : [];
                    return rects.length === 1;
                }""")
                runner.check(
                    "1.4 + 补丁 #8 单品 Tab 4（口碑与履约）：含星级评分估算口径、NPS -30.0 (35.0% - 65.0%) 闭合、4 星柱宽 0%、履约说明统一",
                    "-30.0" in tab4_text
                    and "-18.8" not in tab4_text
                    and "含星级评分估算口径：" in tab4_text
                    and "35.0%" in tab4_text
                    and "65.0%" in tab4_text
                    and "-12.5" in tab4_text
                    and "周度星级估算 NPS 趋势" in tab4_text
                    and "仓储履约与承运商物流追踪" in tab4_text
                    and bool(four_star_zero_bar),
                    f"four_star_zero_bar={four_star_zero_bar}",
                )
                snap(pg, "06_product_detail_tab4")

                # =====================================================================
                # 4. JOURNEY A: DRAWER PREVIEW -> HANDOFF -> ANTI-DUP -> ACTIONS
                # =====================================================================
                pg.get_by_role("tab", name="健康与问题诊断").click()
                pg.wait_for_selector("[data-testid=detail-issue-handoff-THM-PQ-01]", timeout=5000)
                pg.locator("[data-testid=detail-issue-handoff-THM-PQ-01]").click()
                pg.wait_for_selector("[role=dialog]", timeout=5000)
                dlg = pg.get_by_role("dialog")
                dlg.get_by_role("tab", name="交接任务包").click()
                pg.wait_for_timeout(200)
                dlg_text = dlg.inner_text()
                _scan_forbidden("drawer_handoff", dlg_text, forbidden_hits)
                note_ph = dlg.locator("textarea#cause-note-input").get_attribute("placeholder") or ""
                expert_opts = " ".join(dlg.locator("select[aria-label='选择目标 Sage App 专家'] option").all_inner_texts())
                has_quote_preview = dlg.locator("[data-testid=handoff-selected-quotes-summary]").count() == 1
                no_mark_verified_btn = dlg.get_by_role("button", name="标记已核实").count() == 0
                stale_hint_before = dlg.locator("[data-testid=drawer-private-stale-hint]").inner_text() if dlg.locator("[data-testid=drawer-private-stale-hint]").count() > 0 else ""
                snap(pg, "06b_drawer_p0_before_handoff")

                dlg.get_by_role("button", name="确认交给专家").click()
                pg.wait_for_timeout(500)
                # Reopen P0 drawer and verify anti-duplicate guard
                pg.locator("[data-testid=detail-issue-handoff-THM-PQ-01]").click()
                pg.wait_for_selector("[role=dialog]", timeout=5000)
                dlg2 = pg.get_by_role("dialog")
                dlg2.get_by_role("tab", name="交接任务包").click()
                pg.wait_for_timeout(200)
                anti_dup_visible = dlg2.locator("[aria-label='已交接防重提示']").count() == 1
                snap(pg, "07_drawer_antidup")
                dlg2.get_by_role("button", name="前往效果回看查看进度").click()
                pg.wait_for_selector("[data-testid=action-lifecycle-stepper]", timeout=8000)
                pg.wait_for_timeout(300)

                act_text = pg.locator("body").inner_text()
                _scan_forbidden("actions", act_text, forbidden_hits)
                has_eval_tip = pg.locator("[data-testid=actions-eval-mode-tip]").count() == 1
                left_card_lines = [
                    ln.strip()
                    for ln in pg.locator("[data-testid=action-list-card]").first.inner_text().splitlines()
                    if ln.strip()
                ]
                no_dup_action_title = len(left_card_lines) == len(set(left_card_lines))
                runner.check(
                    "3.1 + 1.5 + 补丁 #7/#9 闭环 A（抽屉→交接→防重→效果回看）：实时滞后提示、防重拦截、左卡无重名、已派发·待专家接单、待落地复测",
                    "硅胶垫圈" not in note_ph
                    and "电气与过热安全隐患" in note_ph
                    and "商品运营与详情页专家" not in expert_opts
                    and has_quote_preview
                    and no_mark_verified_btn
                    and ("同步于" in stale_hint_before and "天前" in stale_hint_before)
                    and anti_dup_visible
                    and has_eval_tip
                    and no_dup_action_title
                    and "产品安全与客诉响应专家 · 基线" in act_text
                    and "已派发 · 待专家接单" in act_text
                    and "待落地复测" in act_text
                    and "公开评论" in act_text
                    and "50.0%" in act_text
                    and "-30.0" in act_text
                    and "47.5%" not in act_text,
                    f"stale_hint={stale_hint_before!r} left_lines={left_card_lines} anti_dup={anti_dup_visible}",
                )
                snap(pg, "08_actions")

                # =====================================================================
                # 5. JOURNEY B: QUERY -> SNIPPET SAVE -> REPORTS WORKSPACE & READINESS GATING
                # =====================================================================
                pg.goto(f"{base_url}/#/workbench/new")
                pg.wait_for_selector("[data-testid=query-product-select]", timeout=10000)
                pg.wait_for_timeout(300)
                q_init_text = pg.locator("body").inner_text()
                _scan_forbidden("query_init", q_init_text, forbidden_hits)
                default_prod_val = pg.locator("[data-testid=query-product-select]").input_value()
                own_theme_texts = pg.locator("[data-testid=query-theme-select] option").all_inner_texts()
                theme_opts_count = len(own_theme_texts)
                own_theme_sum = sum(
                    int(m.group(1))
                    for txt in own_theme_texts[1:]
                    if (m := re.search(r"\((\d+)(?:\s*条)?\)", txt))
                )
                # Switch product to __all__ and verify theme counts dynamically re-aggregate to 168
                pg.locator("[data-testid=query-product-select]").select_option("__all__")
                pg.wait_for_timeout(350)
                all_theme_texts = pg.locator("[data-testid=query-theme-select] option").all_inner_texts()
                all_theme_sum = sum(
                    int(m.group(1))
                    for txt in all_theme_texts[1:]
                    if (m := re.search(r"\((\d+)(?:\s*条)?\)", txt))
                )
                # Switch back to __own__
                pg.locator("[data-testid=query-product-select]").select_option("__own__")
                pg.wait_for_timeout(300)

                # Patch Bug #3: Run "本品全部 1 星差评" and verify P0 pinned != most frequent theme!
                pg.locator("input[aria-label='输入查数问题']").fill("本品全部 1 星差评")
                pg.get_by_role("button", name="立即查数").click()
                pg.wait_for_selector("[data-testid=query-4part-answer]", timeout=10000)
                pg.wait_for_timeout(300)
                q_1star_text = pg.locator("[data-testid=query-4part-answer]").inner_text()
                snap(pg, "09a_query_1star")
                runner.check(
                    "补丁 #3 + #5 智能查数口径：主题下拉计数随商品动态切换(本品 48 条 vs 全部 168 条)、1 星差评摘要区分 P0 置顶(1条)与最集中议题密封渗漏(4条)",
                    own_theme_sum == 48
                    and all_theme_sum == 168
                    and "含 1 条 P0 安全高危原话（已置顶）" in q_1star_text
                    and "命中条数最集中议题为「密封渗漏与防水失效」（4 条）" in q_1star_text
                    and "最集中议题为「电气与过热安全隐患」" not in q_1star_text,
                    f"own_sum={own_theme_sum} all_sum={all_theme_sum} summary={q_1star_text[:180]!r}",
                )

                # Run small-sample query (发烫 -> 2 P0 hits < 10) to verify P0 banner + zero % in chart + NL chip sync!
                pg.locator("input[aria-label='输入查数问题']").fill("本品发烫高危原话")
                pg.get_by_role("button", name="立即查数").click()
                pg.wait_for_selector("[data-testid=query-4part-answer]", timeout=10000)
                pg.wait_for_timeout(300)
                q_res_text = pg.locator("body").inner_text()
                _scan_forbidden("query_res", q_res_text, forbidden_hits)
                has_p0_banner = pg.locator("[data-testid=query-p0-banner]").count() == 1
                has_parsed_chips = pg.locator("[data-testid=query-parsed-chips]").count() == 1
                no_pct_in_small_chart = "%" not in (
                    pg.locator("[data-testid=query-4part-answer] svg").first.get_attribute("aria-label") or ""
                )
                no_circled_headers = all(x not in q_res_text for x in ("① 结论摘要", "② 统计口径", "③ 可核验", "④ 行动转化"))

                # Save snippet & check counter increments to (1)
                pg.locator("[data-testid=query-save-snippet-btn]").click()
                pg.wait_for_timeout(200)
                counter_text = pg.locator("[data-testid=query-saved-snippets-counter]").inner_text()
                snap(pg, "09_query_result")

                runner.check(
                    "2.4 + 3.2a 智能查数闭环：默认选中本品、精简活跃主题、NL 条件回填标签、P0 置顶预警、小样本分布图不出 %、去乱序编号、素材计数 +1",
                    default_prod_val == "__own__"
                    and theme_opts_count < 20
                    and has_p0_banner
                    and has_parsed_chips
                    and no_pct_in_small_chart
                    and no_circled_headers
                    and ("(1)" in counter_text or "（1）" in counter_text),
                    f"prod={default_prod_val} themes={theme_opts_count} counter={counter_text}",
                )

                # Navigate to Reports Center via header snippet button
                pg.locator("[data-testid=query-saved-snippets-counter]").click()
                pg.wait_for_selector("[data-testid=report-template-workspace]", timeout=10000)
                pg.wait_for_timeout(300)
                rep_ws_text = pg.locator("body").inner_text()
                _scan_forbidden("reports_ws", rep_ws_text, forbidden_hits)

                # Verify blocked Template #8 (AI 搜索可见性报告) blocks generation
                pg.locator("[data-template-code='8']").first.click()
                pg.wait_for_selector("[data-testid=report-blocked-panel]", timeout=5000)
                blocked_has_no_gen = pg.get_by_role("button", name="确认规划并生成报告").count() == 0
                snap(pg, "10_reports_blocked_tpl8")

                # Select ready Template #3 (月度 NPS 与竞品对标报告), verify checked snippet import, generate!
                pg.locator("[data-template-code='3']").first.click()
                pg.wait_for_selector("[data-testid=report-snippet-selector]", timeout=5000)
                snippet_checked = pg.locator("[data-testid=report-snippet-selector] input[type=checkbox]").first.is_checked()
                pg.get_by_role("button", name="确认规划并生成报告").click()
                pg.wait_for_url(re.compile(r"#/reports\?id=rpt_"), timeout=20000)
                pg.wait_for_timeout(400)
                rep_body_text = pg.locator("body").inner_text()
                _scan_forbidden("reports_body", rep_body_text, forbidden_hits)
                snap(pg, "11_reports_generated_nps")

                runner.check(
                    "1.6 + 3.2b 报告中心闭环：未接入模板 #8 禁止生成、冷启动工作台可勾选查数素材、报告 #3 生成后 NPS=-30.0 全站一致",
                    blocked_has_no_gen
                    and snippet_checked
                    and "-30.0" in rep_body_text
                    and "-18.8" not in rep_body_text,
                    f"blocked_no_gen={blocked_has_no_gen} snippet_checked={snippet_checked}",
                )

                # =====================================================================
                # 6. JOURNEY C: CONNECTORS CONTRADICTIONS + 1-CLICK SYNC -> 0 STALE SITE-WIDE
                # =====================================================================
                pg.goto(f"{base_url}/#/connectors")
                pg.wait_for_selector("[data-testid=connectors-platform-grid]", timeout=10000)
                pg.wait_for_timeout(300)
                conn_text = pg.locator("body").inner_text()
                _scan_forbidden("connectors", conn_text, forbidden_hits)
                first_platforms = [
                    pg.locator("[data-testid=connectors-platform-grid] [data-platform]").nth(i).get_attribute("data-platform")
                    for i in range(3)
                ]
                coverage_ok = (
                    "数据覆盖" in conn_text
                    and "公开评论" in conn_text
                    and "订单与退货" in conn_text
                    and "客服工单" in conn_text
                    and "上传 CSV（11 类）" in conn_text
                )
                snap(pg, "12_connectors_before_sync")

                pg.locator("[data-testid=connectors-sync-all-stale-btn]").click()
                pg.wait_for_timeout(800)
                conn_after_sync = pg.locator("main").inner_text()
                stale_cards_after = pg.locator("[data-state=stale]").count()
                pg.goto(f"{base_url}/#/workbench")
                pg.wait_for_selector("section[data-section='urgent'] article", timeout=10000)
                pg.wait_for_timeout(300)
                ov_after_sync = pg.locator("main").inner_text()
                has_stale_conn = "数据更新于" in conn_after_sync or stale_cards_after > 0
                has_stale_ov1 = "尚未同步最新数据" in ov_after_sync
                has_stale_ov2 = "立即更新（不扣费）" in ov_after_sync
                # Patch #9: After sync clears stale state, opening a finding with private quotes hides the stale hint!
                pg.locator("section[data-section='urgent'] article").nth(1).get_by_role(
                    "button", name=re.compile("核验并交给专家|查看交接进度")
                ).click()
                pg.wait_for_selector("[role=dialog]", timeout=5000)
                dlg_post_sync = pg.get_by_role("dialog")
                dlg_post_sync.get_by_role("tab", name="交接任务包").click()
                pg.wait_for_timeout(250)
                stale_hint_after_sync = dlg_post_sync.locator("[data-testid=drawer-private-stale-hint]").count()
                dlg_post_sync.get_by_role("button", name="关闭").click()
                runner.check(
                    "3.3 + 补丁 #8/#9 数据源与全站同步：统一覆盖进度条、4 页签与一键同步后全站及抽屉滞后提示清零",
                    coverage_ok
                    and set(first_platforms[:2]) == {"shopify", "zendesk"}
                    and not has_stale_conn
                    and not has_stale_ov1
                    and not has_stale_ov2
                    and stale_hint_after_sync == 0,
                    f"first={first_platforms} coverage={coverage_ok} stale_conn={has_stale_conn} stale_hint_after={stale_hint_after_sync}",
                )

                # =====================================================================
                # 7. CONNECT EXPERT MODAL CHECK (L1 title, off-impacts, 2-step revoke)
                # =====================================================================
                pg.locator("button[aria-haspopup=dialog]:has-text('Sage App 专家')").click()
                pg.wait_for_selector("[role=dialog]", timeout=5000)
                ex_dlg = pg.get_by_role("dialog")
                ex_text = ex_dlg.inner_text()
                _scan_forbidden("expert_modal", ex_text, forbidden_hits)
                ex_dlg.get_by_role("button", name="一键撤销全部授权").click()
                pg.wait_for_selector("[data-testid=revoke-all-confirm-bar]", timeout=3000)
                confirm_text = ex_dlg.locator("[data-testid=revoke-all-confirm-bar]").inner_text()
                snap(pg, "13_expert_modal")
                ex_dlg.get_by_role("button", name="取消").click()
                ex_dlg.get_by_role("button", name="完成设置").click()
                runner.check(
                    "3.4 Sage App 专家授权弹窗：L1 改名且统一动词、L1–L4 展示关闭影响、一键撤销含二次确认且明示保留历史记录",
                    "风险议题摘要与交接基础信息" in ex_text
                    and "确认交给专家" in ex_text
                    and "关闭影响：" in ex_text
                    and "不会删除任何历史交接与回看记录" in confirm_text,
                    ex_text[:180],
                )

                # =====================================================================
                # 8. EXTREME STATE: 0-HIT FILTER GUARD (NO NaN / Infinity% / CONSOLE ERRORS)
                # =====================================================================
                pg.goto(f"{base_url}/#/workbench/new")
                pg.wait_for_selector("input[aria-label='按原文或译文关键词精确筛选']", timeout=10000)
                pg.locator("input[aria-label='按原文或译文关键词精确筛选']").fill("zzz_nonexistent_999")
                pg.get_by_role("button", name="立即查数").click()
                pg.wait_for_timeout(450)
                zero_text = pg.locator("body").inner_text()
                runner.check(
                    "5.1 极端态兜底：0 命中筛选展示清晰空态，零 NaN / Infinity%，零控制台报错与未捕获异常",
                    "当前条件未命中符合的原话" in zero_text
                    and "NaN" not in zero_text
                    and "Infinity" not in zero_text
                    and len(console_errors) == 0
                    and len(page_errors) == 0,
                    f"console_errors={console_errors} page_errors={page_errors}",
                )

                # =====================================================================
                # 9. SITE-WIDE FORBIDDEN COPY ZERO-HITS ASSERTION
                # =====================================================================
                runner.check(
                    "4.2 全站文本扫描清零：所有页面 0 处工程/Prompt 词、0 处 ▶ 箭头、0 处重复裸文本",
                    len(forbidden_hits) == 0,
                    "; ".join(forbidden_hits[:10]),
                )

            finally:
                browser.close()

    return runner.summary()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run final pre-reskin seal verification suite.")
    parser.add_argument("--base", default=DEFAULT_BASE_URL, help="Frontend base URL")
    parser.add_argument("--screenshots-dir", default="", help="Optional directory to save verification screenshots")
    args = parser.parse_args()
    return run(args.base, screenshots_dir=args.screenshots_dir)


if __name__ == "__main__":
    raise SystemExit(main())
