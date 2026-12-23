#!/usr/bin/env python3
"""G1 browser E2E: drawer 4-step stepper, 12-week trend, counter-quotes, clean new-user query & actions."""

from __future__ import annotations

import argparse
import sys

from playwright.sync_api import sync_playwright

from _common import CheckRunner, DEFAULT_BASE_URL, ephemeral_backend, route_api_to
from empty_server import EMPTY_TOKENS, setup_empty_tenants


def run(base_url: str = DEFAULT_BASE_URL) -> int:
    runner = CheckRunner()
    errs = []

    with ephemeral_backend(tokens=EMPTY_TOKENS, setup_db=setup_empty_tenants) as (empty_origin, _, _):
        with sync_playwright() as p:
            browser = p.chromium.launch()

            # 1) Ready workspace: drawer 4-step progress bar, 12-week trend, counter-quotes, source breakdown
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1500)
            pg.locator("button.card-link-btn").first.click()
            pg.wait_for_timeout(500)
            dlg = pg.get_by_role("dialog")
            dlg_text = dlg.inner_text()

            stepper = dlg.locator(".drawer-stepper li")
            runner.check(
                "抽屉：显示 4 步进度条（1. 发现 → 2. 核验判断 → 3. 交给专家 → 4. 口碑回看）",
                stepper.count() == 4
                and "1. 发现" in dlg_text
                and "2. 核验判断" in dlg_text
                and "3. 交给专家" in dlg_text
                and "4. 口碑回看" in dlg_text,
            )

            # Confirm cause updates step 2 to 已完成 live
            dlg.get_by_role("button", name="确认原因").click()
            pg.wait_for_timeout(600)
            step2_text = stepper.nth(1).inner_text()
            runner.check("抽屉：点击确认原因后第 2 步变为已完成", "已完成" in step2_text or "✓" in step2_text, step2_text)

            # 12-week trend chart + accessible 12-row table toggle
            runner.check("抽屉：包含近 12 周趋势图", "近 12 周" in dlg.inner_text())
            dlg.locator("button.chart-toggle").first.click()
            pg.wait_for_timeout(200)
            trend_rows = dlg.locator(".chart-frame table tbody tr").count()
            runner.check("抽屉：12 周趋势切换数据表包含 12 周数据", trend_rows == 12, f"rows={trend_rows}")

            # Expand stat details (collapsed by default for Boss lens) to verify source breakdown & labeling method
            dlg.locator("[data-testid='drawer-stat-toggle']").click()
            pg.wait_for_timeout(200)
            dlg_text_expanded = dlg.inner_text()
            runner.check(
                "抽屉：展示来源构成与打标方式（已排除规则兜底）",
                "来源构成：" in dlg_text_expanded and "模型打标" in dlg_text_expanded,
            )
            dlg.get_by_role("tab", name="原话核验", exact=False).click()
            pg.wait_for_timeout(300)
            counter_sec = dlg.locator("section[aria-label='反面原话']").inner_text()
            runner.check(
                "抽屉：P0 安全红线项豁免反面好评",
                "免展示反面好评" in counter_sec,
                counter_sec.replace("\n", " ")[:160],
            )
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(200)
            # Non-P0 regular risk drawer MUST still show counter quotes + translation
            pg.locator("section", has=pg.locator("#urgent-heading")).locator("article").nth(1).locator("button.card-link-btn").click()
            pg.wait_for_selector("[role=dialog]")
            dlg2 = pg.get_by_role("dialog")
            dlg2.get_by_role("tab", name="原话核验", exact=False).click()
            pg.wait_for_timeout(300)
            counter_sec2 = dlg2.locator("section[aria-label='反面原话']").inner_text()
            runner.check(
                "抽屉：常规风险展示反面原话与干净中文对照（无重复 [机器翻译] 前缀）",
                "反面原话" in counter_sec2 and "整段车程" in counter_sec2 and "[机器翻译]" not in counter_sec2,
                counter_sec2.replace("\n", " ")[:160],
            )
            pg.keyboard.press("Escape")

            # Ready workspace: actions page uses real weekly trend chart without default sample WarmSprout cards
            pg.goto(f"{base_url}/#/actions")
            pg.wait_for_timeout(1500)
            am = pg.locator("main").inner_text()
            runner.check(
                "效果回看（已就绪）：默认显示本工作区真实周度曲线，示例默认收起",
                "周度正面口碑走势（真实数据）" in am
                and "暖芽 Pro 硅胶密封圈加厚改良" not in am,
            )
            pg.locator("button.chart-toggle").first.click()
            pg.wait_for_timeout(200)
            runner.check(
                "效果回看（已就绪）：真实趋势图可切换数据表",
                pg.locator(".chart-frame table tbody tr").count() == 7,
            )
            pg.close()

            # 2) New user (tok_new): QueryPage and ActionsPage must NOT display sample results
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            pg.on("pageerror", lambda e: errs.append(str(e)))
            route_api_to(pg, empty_origin, bearer_token="tok_new")
            pg.goto(f"{base_url}/#/workbench/new")
            pg.wait_for_timeout(1500)
            qm = pg.locator("main").inner_text()
            runner.check(
                "查数页（未接入新用户）：显示未接入引导且不显示 857 条/星护宝示例结果",
                pg.locator("[data-state=not_connected]").count() == 1
                and "还没有接入你的商品数据" in qm
                and "857" not in qm
                and "星护宝" not in qm
                and "正向 76%" not in qm,
            )
            pg.goto(f"{base_url}/#/actions")
            pg.wait_for_timeout(1500)
            am = pg.locator("main").inner_text()
            runner.check(
                "效果回看（未接入新用户）：显示未接入引导且不显示示例归因卡片",
                pg.locator("[data-state=not_connected]").count() == 1
                and "暖芽 Pro 硅胶密封圈" not in am,
            )
            pg.close()

            # 3) Collecting user (tok_col): QueryPage shows computing state, no sample results
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            pg.on("pageerror", lambda e: errs.append(str(e)))
            route_api_to(pg, empty_origin, bearer_token="tok_col")
            pg.goto(f"{base_url}/#/workbench/new")
            pg.wait_for_timeout(1500)
            qm = pg.locator("main").inner_text()
            runner.check(
                "查数页（收集中用户）：显示收集中状态且不显示示例结果",
                pg.locator("[data-state=computing]").count() == 1
                and "正在收集第一批评论" in qm
                and "857" not in qm
                and "星护宝" not in qm,
            )
            pg.close()
            browser.close()

    runner.check("G1 全程无脚本错误", not errs, errs)
    return runner.summary()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run G1 PRD gap closure browser E2E check.")
    parser.add_argument("--base", default=DEFAULT_BASE_URL)
    args = parser.parse_args()
    return run(args.base.rstrip("/"))


if __name__ == "__main__":
    sys.exit(main())
