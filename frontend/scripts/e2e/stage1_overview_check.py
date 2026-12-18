#!/usr/bin/env python3
"""Stage 1 Overview skeleton & deduplication browser E2E check:
- Deduplication: no duplicate competitor-gap block, no duplicate bottom stale text, no duplicate NPS tile in Section 3
- Header density & merged Role + SliceFilterBar compact control bar
- Quick-query downgraded into header single-line input with focus-triggered short intent popover
- Strict top-to-bottom decision priority order & P0 safety card visible above the fold
- Adaptive Effect Review: compact single-line strip when 0 actions, expanded progress block after handoff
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
        "tok_s1": {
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
            route_api_to(pg, ep_origin, bearer_token="tok_s1")

            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1500)
            main_text = pg.locator("main").inner_text()

            # 1) Deduplication checks
            stale_nodes = pg.evaluate(
                """() => {
                    const out = [];
                    const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
                    let n;
                    while ((n = w.nextNode())) {
                        if (n.textContent.includes('数据过期')) out.push(n.textContent.trim());
                    }
                    return out;
                }"""
            )
            runner.check(
                "去重：全局仅保留顶部 1 条紧凑数据过期提示，无底部重复节点",
                len(stale_nodes) == 1
                and pg.locator("[data-state=stale]").count() == 1
                and "相关工单结论可能滞后" in pg.locator("[data-state=stale]").inner_text(),
                f"stale_nodes={stale_nodes}",
            )

            sec3_text = pg.locator("section", has=pg.get_by_role("heading", name="3. 可扩展监测场景（待接入）")).inner_text()
            runner.check(
                "去重：移除重复竞品短板区块，仅保留 1 条 1+10 对比矩阵入口，且第 3 区不含重复 NPS",
                "竞品短板反击机会" not in main_text
                and main_text.count("查看 1+10 竞品对比矩阵") == 1
                and "推荐意愿" not in sec3_text
                and "NPS" not in sec3_text
                and "查看演示示例与开通说明" in sec3_text,
            )

            # 2) Header + merged control bar + above-the-fold priority
            subtitle = pg.locator(".page-subtitle").first.inner_text()
            header_has_onboard = pg.locator(".page-header button:has-text('新增监测商品与建档')").count() == 1
            merged_bar = pg.locator(".slice-filter-bar")
            bar_has_role = merged_bar.get_by_role("group", name="角色视角切换").count() == 1
            bar_has_window = merged_bar.get_by_label("按时间窗筛选").count() == 1
            runner.check(
                "首屏压缩：页头拆分本品与竞品口径，视角与筛选合并为单栏",
                "本品 1 款" in subtitle
                and "对比竞品 10 款" in subtitle
                and header_has_onboard
                and bar_has_role
                and bar_has_window,
                subtitle,
            )

            urgent_box = pg.locator("#urgent-heading").bounding_box()
            p0_box = pg.locator("section", has=pg.locator("#urgent-heading")).locator("article").first.bounding_box()
            runner.check(
                "首屏可见：1. 现在要你处理与整张 P0 安全卡片完整落入 1440×900 首屏内",
                bool(urgent_box and p0_box and urgent_box["y"] < 480 and (p0_box["y"] + p0_box["height"]) <= 900),
                f"urgent_y={urgent_box and round(urgent_box['y'])}, p0_bottom={p0_box and round(p0_box['y'] + p0_box['height'])}",
            )

            # 3) Strict top-to-bottom decision priority order
            kpi_y = pg.locator(".kpi-pulse-grid").bounding_box()["y"]
            opp_y = pg.get_by_role("heading", name="2. 值得抓住的机会").bounding_box()["y"]
            sec3_y = pg.get_by_role("heading", name="3. 可扩展监测场景（待接入）").bounding_box()["y"]
            eff_y = pg.locator("section[aria-label='口碑效果回看']").bounding_box()["y"]
            runner.check(
                "区域顺序：KPI → 1. 现在要你处理 → 2. 值得抓住的机会 → 3. 可扩展监测场景 → 口碑效果回看",
                kpi_y < urgent_box["y"] < opp_y < sec3_y < eff_y,
                f"kpi={round(kpi_y)} < urgent={round(urgent_box['y'])} < opp={round(opp_y)} < sec3={round(sec3_y)} < eff={round(eff_y)}",
            )

            # 4) Quick query downgraded into header with focus popover & short intent chips
            runner.check(
                "智能查数弱化：主流程中无超长快捷按钮铺开，聚焦后下拉显示 3 个短意图词",
                pg.locator(".quick-query-popover").count() == 0
                and "暖芽便携恒温温奶器 Pro 近期差评集中在哪些主题" not in main_text,
            )
            q_input = pg.get_by_label("输入数据问题")
            q_input.focus()
            pg.wait_for_timeout(200)
            pop_text = pg.locator(".quick-query-popover").inner_text()
            runner.check(
                "快捷查数下拉：展示短意图词与完整查数页引导",
                "近期差评主题" in pop_text
                and "竞品好评对比" in pop_text
                and "近 30 天渗漏原话" in pop_text
                and "前往「查数」页" in pop_text,
            )

            # Execution command guardrail still works from header quick-query
            q_input.fill("帮我写一封邮件")
            q_input.press("Enter")
            pg.wait_for_timeout(200)
            runner.check(
                "快捷查数边界守护：输入写作指令触发交给专家提示",
                "检测到执行/撰写需求" in pg.locator("main").inner_text(),
            )
            pg.get_by_role("button", name="收起").click()

            # 5) Adaptive Effect Review: empty compact bar -> expanded after handoff
            empty_bar = pg.locator(".overview-effect-empty-bar")
            runner.check(
                "口碑效果回看（0 项空态）：收敛为紧凑单行引导条且含定位 P0 按钮",
                empty_bar.count() == 1
                and empty_bar.bounding_box()["height"] < 80
                and "尚未交给专家" in empty_bar.inner_text()
                and empty_bar.get_by_role("button", name="定位 P0 安全项").count() == 1,
            )

            # Trigger handoff from P0 drawer -> Effect Review automatically expands
            pg.locator("button.card-link-btn").first.click()
            pg.wait_for_timeout(400)
            pg.locator("[data-testid='drawer-next-handoff-btn']").click()
            pg.wait_for_timeout(200)
            pg.locator("[data-testid='drawer-confirm-handoff-btn']").click()
            pg.wait_for_timeout(1200)
            eff_after = pg.locator("section[aria-label='口碑效果回看']")
            runner.check(
                "口碑效果回看（有交接后）：自动展开进度列表与 21 天归因区",
                pg.locator(".overview-effect-empty-bar").count() == 0
                and "最新交接" in eff_after.inner_text()
                and "21 天口碑归因" in eff_after.inner_text(),
            )

            # Clicking short intent chip navigates to /workbench/new
            pg.get_by_label("输入数据问题").focus()
            pg.wait_for_timeout(150)
            pg.locator(".quick-query-popover").get_by_role("button", name="近期差评主题").click()
            pg.wait_for_timeout(800)
            runner.check(
                "快捷查数跳转：点击短意图词携带上下文直达查数页",
                "#/workbench/new" in pg.url,
                pg.url,
            )

            browser.close()

    runner.check("Stage 1 全程无脚本错误", not errs, errs)
    return runner.summary()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Stage 1 Overview skeleton & deduplication E2E check.")
    parser.add_argument("--base", default=DEFAULT_BASE_URL)
    args = parser.parse_args()
    return run(args.base.rstrip("/"))


if __name__ == "__main__":
    sys.exit(main())
