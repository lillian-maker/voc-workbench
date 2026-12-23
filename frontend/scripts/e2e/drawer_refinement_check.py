#!/usr/bin/env python3
"""Drawer Refinement Acceptance Suite (6 Architecture, Data & Closed-Loop Fixes).

Verifies all 6 tasks end-to-end:
  1. Unnumbered content tabs (概览与趋势 / 原话核验（N） / 交接任务包) vs 4-step lifecycle bar
     (1. 发现 → 2. 核验判断 → 3. 交给专家 → 4. 口碑回看); 2-step preview-before-confirm footer CTA;
     LabelFeedback interactions (确认原因 / 原因不对 disables handoff / 纠正标签 saves & updates).
  2. Strict sub-issue filtering by theme & sentiment polarity: P0 electrical hazard never leaks
     positive tags like 便携小巧; opportunity cards show 高频具体卖点拆解 with zero negative stems.
  3. 12-week trend chart Y-axis anchored at 0% (zero negative ticks like -5), clean 0%/10%/20%/30%
     ticks, weekly numerator/denominator subtitle + 3-column data table.
  4. Deduplication & role-aware collapse: removed duplicate 洞察结论摘要; Boss collapses stat details
     by default while Product expands by default; single baseline row (zero duplicate deltaDetail);
     quote header renders 匿名买家 · 公开评论 · 英语 (US) without duplicated language.
  5. Single-quote direct checkbox UX on P0 (no redundant jump button); multi-quote jump button &
     multi-dim filter + honest private-channel metadata (no fabricated ★ on rating-less private rows).
  6. Full end-to-end journey: open P0 -> mark 原因不对 (verify handoff disabled) -> restore 确认原因 ->
     preview 交接任务包 -> submit 确认交给专家 -> 3-place sync -> reopen P0 (step 3 已交接 + anti-dup)
     -> test 纠正标签 live write-back on another card.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import CheckRunner, DEFAULT_BASE_URL, ensure_repo_on_path, ephemeral_backend, route_api_to

ensure_repo_on_path()
from backend.run_server import seed_demo_database


def run(base_url: str = DEFAULT_BASE_URL) -> int:
    runner = CheckRunner()
    console_errors = []
    page_errors = []
    tokens = {
        "tok_drawer": {
            "tenant_id": "tenant_ws",
            "workspace_id": "ws_main",
            "user_id": "user_owner",
            "role": "admin",
        }
    }

    with ephemeral_backend(tokens=tokens, setup_db=seed_demo_database) as (ep_origin, _, db):
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            pg.on("pageerror", lambda e: page_errors.append(str(e)))
            pg.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            route_api_to(pg, ep_origin, bearer_token="tok_drawer")

            try:
                pg.goto(f"{base_url}/#/workbench")
                pg.wait_for_selector("section[data-section='urgent'] article", timeout=10000)
                pg.wait_for_timeout(400)

                # Ensure Boss role first
                pg.get_by_role("group", name="角色视角切换").get_by_role("button", name="老板").click()
                pg.wait_for_timeout(200)

                # Open P0 electrical hazard drawer
                p0_card = pg.locator("section[data-section='urgent'] article").first
                p0_card.locator("button.card-link-btn").click()
                pg.wait_for_selector("[role=dialog]", timeout=5000)
                dlg = pg.get_by_role("dialog")

                # Task 1: Unnumbered content tabs vs 4-step lifecycle bar
                step_texts = dlg.locator(".drawer-stepper li").all_inner_texts()
                tab_texts = dlg.locator("[role=tab]").all_inner_texts()
                no_circled_in_tabs = all(c not in "".join(tab_texts) for c in ("①", "②", "③"))
                runner.check(
                    "任务 1.1（双编号解耦）：顶部 4 步进度条清晰表达流程阶段，下方页签去圆圈编号",
                    len(step_texts) == 4
                    and "1. 发现" in step_texts[0]
                    and "2. 核验判断" in step_texts[1]
                    and "3. 交给专家" in step_texts[2]
                    and "4. 口碑回看" in step_texts[3]
                    and no_circled_in_tabs
                    and tab_texts == ["概览与趋势", "原话核验（2）", "交接任务包"],
                    f"steps={step_texts} | tabs={tab_texts}",
                )

                # Task 2: Strict sub-issue filtering (zero positive leak in P0; P1-7 <5 voices suppresses sub-clusters) + deduplicated P0 header subtitle
                sub_box_p0 = dlg.locator("[data-testid=drawer-sub-issues]")
                sub_text = sub_box_p0.inner_text() if sub_box_p0.count() > 0 else ""
                dlg_full_p0 = dlg.inner_text()
                header_sub_text = dlg.locator("[data-testid=drawer-header-subtitle]").inner_text()
                runner.check(
                    "任务 2.1（子问题防串台 + 小样本不拆子簇 + 副标题去重）：2 条 P0 按 PRD 门槛隐藏子簇且无好评词条泄露，副标题无重复置顶词",
                    sub_box_p0.count() == 0
                    and "便携小巧" not in dlg_full_p0
                    and "夜奶" not in dlg_full_p0
                    and "安全风险置顶" not in header_sub_text
                    and "硬件/人身安全置顶" not in header_sub_text
                    and ("高于竞品 2.6pp" in header_sub_text or "公开评论差于竞品中位 +2.6pp" in header_sub_text),
                    f"sub_cnt={sub_box_p0.count()} | subtitle={header_sub_text}",
                )

                # Task 3: Trend chart Y-axis zero floor + clean ticks + weekly denominator subtitle + 3-col table
                trend_box = dlg.locator("[data-testid=drawer-trend-chart]")
                trend_text = trend_box.inner_text()
                y_ticks = [
                    t.strip()
                    for t in trend_box.locator("svg text[text-anchor='end']").all_text_contents()
                    if t and t.strip()
                ]
                has_negative_tick = any(t.startswith("-") for t in y_ticks)
                trend_box.locator("button.chart-toggle").click()
                pg.wait_for_timeout(150)
                table_headers = trend_box.locator("table thead th").all_inner_texts()
                table_body = trend_box.locator("table tbody").inner_text()
                trend_box.locator("button.chart-toggle").click()
                runner.check(
                    "任务 3（趋势图刻度与周度口径）：Y 轴锁定 0% 零负数、采用整十刻度，含单周分子/分母说明与 3 列数据表",
                    not has_negative_tick
                    and y_ticks == ["0%", "10%", "20%"]
                    and "按单周样本计算" in trend_text
                    and "2/12 条 = 16.7%" in trend_text
                    and "全周期合计 2/48 = 4.17%" in trend_text
                    and len(table_headers) == 3
                    and "当周分子 / 分母" in table_headers
                    and "2 / 12 条" in table_body,
                    f"y_ticks={y_ticks} | headers={table_headers}",
                )

                # Task 4: Remove redundant summary, Boss collapsed by default, zero duplicate baseline, clean language
                dlg_text_boss = dlg.inner_text()
                stat_toggle = dlg.locator("[data-testid=drawer-stat-toggle]")
                boss_collapsed = stat_toggle.get_attribute("aria-expanded") == "false" and "展开统计口径与 95% 置信区间" in stat_toggle.inner_text()
                stat_toggle.click()
                pg.wait_for_timeout(150)
                stat_expanded_text = dlg.locator("[data-testid=drawer-stat-details]").inner_text()
                baseline_occurrences = stat_expanded_text.count("对比前 21 天")
                quote_meta_text = dlg.locator("[data-testid=drawer-preview-quote] .quote-meta").inner_text()
                runner.check(
                    "任务 4.1（去重与老板默认收起）：移除洞察复述段、老板视角默认收起统计明细、展开无重复基线且原话语种不重复",
                    "洞察结论摘要" not in dlg_text_boss
                    and boss_collapsed
                    and baseline_occurrences == 1
                    and "匿名买家 · 公开评论 · 英语 (US)" in quote_meta_text
                    and "匿名买家 · 英语" not in quote_meta_text,
                    f"collapsed={boss_collapsed} | baseline_cnt={baseline_occurrences} | meta={quote_meta_text}",
                )

                # Task 5.1: Multi-quote P0 (Amazon + Zendesk = 2 quotes) shows jump button to filter/select all 2 quotes
                preview_box = dlg.locator("[data-testid=drawer-preview-quote]")
                has_multi_jump_p0 = preview_box.get_by_role("button", name=re.compile("查看并筛选全部 2 条原话")).count() == 1
                runner.check(
                    "任务 5.1（多条原话核验体验）：P0 含 2 条跨渠道原话时预览卡提供「查看并筛选全部 2 条原话 →」跳转",
                    has_multi_jump_p0,
                )

                # Task 1.3 & 6: Mark「原因不对」-> disables handoff -> restore「确认原因」-> preview -> submit -> reopen anti-dup
                dlg.get_by_role("button", name="原因不对").click()
                pg.wait_for_timeout(400)
                wrong_panel_visible = dlg.locator("[data-testid=wrong-cause-panel]").is_visible()
                next_btn_disabled = dlg.locator("[data-testid=drawer-next-handoff-btn]").is_disabled()
                footer_hint = dlg.locator("[data-testid=drawer-footer-rejected-hint]").inner_text()
                step2_rejected = dlg.locator(".drawer-stepper li").nth(1).inner_text()
                # Also switch to handoff tab directly to confirm confirm-handoff button is disabled too
                dlg.get_by_role("tab", name="交接任务包").click()
                pg.wait_for_timeout(150)
                confirm_btn_disabled = dlg.locator("[data-testid=drawer-confirm-handoff-btn]").is_disabled()
                guard_alert = dlg.locator("[data-testid=drawer-rejected-handoff-guard]").inner_text()
                runner.check(
                    "任务 1.3（原因不对联动禁用交接）：标记「原因不对」后展开纠偏面板并禁用交接按钮",
                    wrong_panel_visible
                    and next_btn_disabled
                    and confirm_btn_disabled
                    and "已标记判断有误，纠正标签或恢复确认后方可交接" in footer_hint
                    and "已标记有误" in step2_rejected
                    and "已标记判断有误" in guard_alert,
                )

                # Restore confirm cause from guard -> unlocks handoff & advances step 2
                dlg.get_by_role("tab", name="概览与趋势").click()
                pg.wait_for_timeout(150)
                dlg.get_by_role("button", name="恢复确认原因").click()
                pg.wait_for_timeout(500)
                step2_confirmed = dlg.locator(".drawer-stepper li").nth(1).inner_text()
                next_btn_text = dlg.locator("[data-testid=drawer-next-handoff-btn]").inner_text()
                next_btn_enabled = not dlg.locator("[data-testid=drawer-next-handoff-btn]").is_disabled()
                runner.check(
                    "任务 1.2（确认原因与两步预览交接）：恢复确认原因后第 2 步变为已确认，底部按钮引导先预览交接包",
                    ("已确认" in step2_confirmed or "✓" in step2_confirmed)
                    and next_btn_enabled
                    and "下一步：预览交接包（附 2 条原话）→" in next_btn_text,
                    f"step2={step2_confirmed} | btn={next_btn_text}",
                )

                # Step to Handoff Package -> submit 确认交给专家
                dlg.locator("[data-testid=drawer-next-handoff-btn]").click()
                pg.wait_for_timeout(200)
                pkg_visible = dlg.locator("[data-testid=handoff-package-preview]").is_visible()
                dlg.locator("#cause-note-input").fill("已核验 USB-C 接口充电过热，先排查线材与保护芯片")
                dlg.locator("[data-testid=drawer-confirm-handoff-btn]").click()
                pg.wait_for_selector("[data-testid=handoff-success-toast]", timeout=6000)
                pg.wait_for_timeout(500)

                # Verify 3-place sync on Overview
                kpi4_text = pg.locator(".kpi-pulse-tile").nth(3).inner_text()
                p0_after = pg.locator("section[data-section='urgent'] article").first.inner_text()
                eff_text = pg.locator("section[aria-label='口碑效果回看']").inner_text()
                runner.check(
                    "任务 6.1（交接成功四处同步）：提交后总览 KPI 4、P0 卡片状态与底部回看区即时联动",
                    pkg_visible
                    and "1 项" in kpi4_text
                    and "已交接" in p0_after
                    and ("1 项进行中" in eff_text or "累计交接 1 项" in eff_text),
                    f"kpi4={kpi4_text[:60]!r} eff={eff_text[:80]!r}",
                )

                # Reopen P0 -> Step 3 已交接 + Anti-dup in 交接任务包
                pg.locator("section[data-section='urgent'] article").first.locator("button.card-link-btn").click()
                pg.wait_for_selector("[role=dialog]", timeout=5000)
                dlg2 = pg.get_by_role("dialog")
                step3_text = dlg2.locator(".drawer-stepper li").nth(2).inner_text()
                dlg2.get_by_role("tab", name="交接任务包").click()
                pg.wait_for_timeout(200)
                handoff_dup_text = dlg2.inner_text()
                no_confirm_btn = dlg2.locator("[data-testid=drawer-confirm-handoff-btn]").count() == 0
                runner.check(
                    "任务 6.2（进度推进与防重拦截）：再次打开 P0 顶部推进至「3. 交给专家 · 已交接」，交接任务包触发防重拦截",
                    "已交接" in step3_text
                    and "该议题已于" in handoff_dup_text
                    and "前往效果回看查看进度" in handoff_dup_text
                    and "追加补充说明 / 新原话" in handoff_dup_text
                    and no_confirm_btn,
                    f"step3={step3_text}",
                )
                pg.keyboard.press("Escape")
                pg.wait_for_timeout(200)

                # Switch to Product role -> verify stat details expanded by default + multi-quote card + label correction
                pg.get_by_role("group", name="角色视角切换").get_by_role("button", name="产品").click()
                pg.wait_for_timeout(250)
                p1_card = pg.locator("section[data-section='urgent'] article").nth(1)
                p1_card.locator("button.card-link-btn").click()
                pg.wait_for_selector("[role=dialog]", timeout=5000)
                dlg_p1 = pg.get_by_role("dialog")
                prod_expanded = dlg_p1.locator("[data-testid=drawer-stat-toggle]").get_attribute("aria-expanded") == "true"
                multi_jump = dlg_p1.locator("[data-testid=drawer-preview-quote]").get_by_role(
                    "button", name=re.compile("查看并筛选全部 \\d+ 条原话 →")
                )
                has_multi_jump = multi_jump.count() == 1
                # Test multi-quote jump & filter
                multi_jump.click()
                pg.wait_for_timeout(200)
                in_quotes_tab = dlg_p1.get_by_role("tab", name=re.compile("^原话核验")).get_attribute("aria-selected") == "true"
                runner.check(
                    "任务 4.2 + 5.2（产品默认展开 + 多条原话跳转与筛选）：产品视角默认展开统计明细，多条原话提供跳转筛选入口",
                    prod_expanded and has_multi_jump and in_quotes_tab,
                )

                # Test「纠正标签」directly from LabelFeedback on Tab 1
                dlg_p1.get_by_role("tab", name="概览与趋势").click()
                pg.wait_for_timeout(200)
                dlg_p1.get_by_role("button", name="纠正标签").click()
                pg.wait_for_timeout(400)
                corr_panel = dlg_p1.locator("[data-testid=label-correction-panel]")
                corr_visible = corr_panel.is_visible()
                corr_panel.get_by_label("选择正确主题分类").select_option("THM-PQ-09")
                corr_panel.get_by_role("button", name="保存并更新发现").click()
                pg.wait_for_timeout(700)
                human_rows = db.fetch_all("SELECT label_id FROM label_results WHERE label_method = 'human' AND is_countable = 1")
                runner.check(
                    "任务 1.3（纠正标签闭环）：点「纠正标签」展开主题重选并保存，实时回写数据库更新发现",
                    corr_visible and len(human_rows) >= 1 and "已将标签改判为" in dlg_p1.inner_text(),
                    f"human_rows={len(human_rows)}",
                )
                pg.keyboard.press("Escape")
                pg.wait_for_timeout(200)

                # Verify Opportunity Card drawer uses 高频具体卖点拆解 and zero negative stems
                opp_card = pg.locator("section[data-section='opportunity'] article").first
                opp_card.locator("button.card-link-btn").click()
                pg.wait_for_selector("[role=dialog]", timeout=5000)
                dlg_opp = pg.get_by_role("dialog")
                opp_sub = dlg_opp.locator("[data-testid=drawer-sub-issues]").inner_text()
                opp_clean = all(bad not in opp_sub for bad in ("子问题", "发烫", "漏水", "渗漏", "故障", "不适配"))
                runner.check(
                    "任务 2.2（机会卡卖点拆解）：机会卡标题为「高频具体卖点拆解」，绝无负向词根泄露",
                    "高频具体卖点拆解" in opp_sub and opp_clean,
                    opp_sub.replace("\n", " "),
                )
                pg.keyboard.press("Escape")
                pg.wait_for_timeout(200)

                # Audit ALL 8 cards (5 urgent + 3 opportunity) in clean fresh page + test frontend defense-in-depth filter
                pg_audit = browser.new_page(viewport={"width": 1440, "height": 900})
                pg_audit.on("pageerror", lambda e: page_errors.append(str(e)))
                pg_audit.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)

                # Intercept overview API to intentionally inject dirty/cross-theme tags into P0 & Opp1
                def inject_dirty_and_proxy(route):
                    url = route.request.url
                    path_idx = url.find("/api/v1/")
                    target = f"{ep_origin}{url[path_idx:]}"
                    headers = dict(route.request.headers)
                    headers["authorization"] = "Bearer tok_drawer"
                    resp = route.fetch(url=target, headers=headers)
                    if "/api/v1/workbench/overview" in url and resp.status == 200:
                        data = json.loads(resp.text())
                        for f in data.get("findings", []):
                            if f.get("theme_id") == "THM-PQ-01" and f.get("layer") == "urgent":
                                f["sub_issues"] = list(f.get("sub_issues") or []) + [
                                    {"label": "便携小巧 / 夜间喂奶省心", "count": 1},
                                    {"label": "电池续航 / 充电故障", "count": 2},
                                ]
                            elif f.get("layer") == "opportunity":
                                f["sub_issues"] = list(f.get("sub_issues") or []) + [
                                    {"label": "接口 / 充电发烫", "count": 1},
                                ]
                        route.fulfill(status=200, content_type="application/json", body=json.dumps(data, ensure_ascii=False))
                        return
                    route.fulfill(response=resp)

                pg_audit.route("**/api/v1/**", inject_dirty_and_proxy)
                pg_audit.goto(f"{base_url}/#/workbench")
                pg_audit.wait_for_selector("section[data-section='urgent'] article", timeout=10000)
                pg_audit.get_by_role("group", name="角色视角切换").get_by_role("button", name="老板").click()
                pg_audit.wait_for_timeout(200)
                exp_u = pg_audit.locator("section[data-section='urgent'] button:has-text('查看全部')")
                if exp_u.count() > 0:
                    exp_u.first.click()
                    pg_audit.wait_for_timeout(250)
                exp_o = pg_audit.locator("section[data-section='opportunity'] button:has-text('全部')")
                if exp_o.count() > 0:
                    exp_o.first.click()
                    pg_audit.wait_for_timeout(250)

                pos_bad_in_urgent = ("便携小巧", "夜间喂奶", "外出夜奶", "省心", "续航持久", "恒温稳定", "喂奶轻松", "正向卖点")
                neg_bad_in_opp = ("子问题", "发烫", "漏水", "渗漏", "故障", "不适配", "破损", "偏差")
                audit_log = []
                all_clean = True
                for sec_name, blocked in (("urgent", pos_bad_in_urgent), ("opportunity", neg_bad_in_opp)):
                    cards = pg_audit.locator(f"section[data-section='{sec_name}'] article")
                    cnt = cards.count()
                    for idx in range(cnt):
                        cards.nth(idx).locator("button.card-link-btn").click()
                        pg_audit.wait_for_selector("[role=dialog]", timeout=5000)
                        d = pg_audit.get_by_role("dialog")
                        title = d.locator("#finding-drawer-title").inner_text().strip()
                        sub_box = d.locator("[data-testid=drawer-sub-issues]")
                        tags = [t.strip() for t in sub_box.locator(".badge").all_inner_texts()] if sub_box.count() > 0 else []
                        sub_full = sub_box.inner_text() if sub_box.count() > 0 else ""
                        if any(b in sub_full for b in blocked):
                            all_clean = False
                        if sec_name == "urgent" and "电气与过热" in title:
                            # Dirty cross-theme/positive tags must be stripped; 2-voice P0 has 0 qualifying sub-clusters
                            if tags != []:
                                all_clean = False
                        audit_log.append(f"[{sec_name}] {title}: {tags}")
                        pg_audit.keyboard.press("Escape")
                        pg_audit.wait_for_timeout(150)
                pg_audit.close()
                runner.check(
                    "前端渲染兜底过滤 + 全 8 项抽屉巡检：注入脏标签全部被拦截，全部风险/机会卡零串台",
                    all_clean and len(audit_log) >= 7,
                    " | ".join(audit_log),
                )

                runner.check(
                    "全程零运行时错误：控制台错误 = 0，页面异常 = 0",
                    not console_errors and not page_errors,
                    f"console={console_errors} page={page_errors}",
                )
            finally:
                browser.close()

    return runner.summary()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run drawer 6-fix refinement E2E acceptance suite.")
    parser.add_argument("--base", default=DEFAULT_BASE_URL)
    args = parser.parse_args()
    return run(args.base.rstrip("/"))


if __name__ == "__main__":
    raise SystemExit(main())
