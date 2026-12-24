#!/usr/bin/env python3
"""First-use / onboarding-state browser check (13 checks)."""

from __future__ import annotations

import argparse
import sys
from contextlib import nullcontext
from pathlib import Path
from typing import Optional

from playwright.sync_api import sync_playwright

from _common import CheckRunner, DEFAULT_BASE_URL, ephemeral_backend, route_api_to
from empty_server import EMPTY_TOKENS, setup_empty_tenants


def _maybe_shot(pg, shots_dir: Optional[Path], filename: str) -> None:
    if shots_dir is None:
        return
    shots_dir.mkdir(parents=True, exist_ok=True)
    pg.screenshot(path=str(shots_dir / filename), full_page=True)


def run(
    base_url: str = DEFAULT_BASE_URL,
    empty_api_url: str = "",
    screenshots_dir: str = "",
) -> int:
    runner = CheckRunner()
    shots = Path(screenshots_dir) if screenshots_dir else None
    backend_ctx = (
        nullcontext((empty_api_url.rstrip("/"), None, None))
        if empty_api_url
        else ephemeral_backend(tokens=EMPTY_TOKENS, setup_db=setup_empty_tenants)
    )

    errs = []
    with backend_ctx as (empty_origin, _, _):
        with sync_playwright() as p:
            browser = p.chromium.launch()

            # 1) 未接入新用户 (tok_new)
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            pg.on("pageerror", lambda e: errs.append(str(e)))
            route_api_to(pg, empty_origin, bearer_token="tok_new")
            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1800)
            m = pg.locator("main").inner_text()
            runner.check("新用户：标题用自己的工作区名", "新卖家 · 客户声音总览" in m)
            runner.check(
                "新用户：显示未接入引导",
                "还没有接入你的商品数据" in m and pg.locator("[data-state=not_connected]").count() == 1,
            )
            runner.check(
                "新用户：不显示示例卡片、查数框和示例数字",
                "1. 现在要你处理" not in m
                and pg.get_by_label("输入数据问题").count() == 0
                and "1218" not in m
                and "暖芽 Pro" not in m,
            )
            runner.check("新用户：副标题不提切换视角", "切换视角" not in m and "视角切换" not in m)
            _maybe_shot(pg, shots, "11_新用户_总览.png")

            pg.get_by_role("button", name="先看示例总览").click()
            pg.wait_for_timeout(400)
            m = pg.locator("main").inner_text()
            runner.check("新用户：展开示例有说明与卡片", "不是你的店铺数据" in m and "1. 现在要你处理" in m)
            pg.locator("button.card-link-btn").first.click()
            pg.wait_for_timeout(500)
            toast = pg.locator(".toast").inner_text() if pg.locator(".toast").count() else ""
            runner.check(
                "新用户：示例卡片不打开交接抽屉",
                pg.get_by_role("dialog").count() == 0 and "这是示例数据" in toast,
                toast,
            )
            _maybe_shot(pg, shots, "12_新用户_示例总览.png")

            pg.get_by_role("button", name="收起示例总览").click()
            pg.wait_for_timeout(300)
            pg.get_by_role("button", name="贴商品链接开始").click()
            pg.wait_for_timeout(800)
            runner.check("新用户：主按钮进首次使用页", pg.url.endswith("#/onboarding"), pg.url)
            pg.goto(f"{base_url}/#/connectors")
            pg.wait_for_timeout(1500)
            m = pg.locator("main").inner_text()
            runner.check(
                "新用户：连接页不再写公开评论已同步",
                "公开评论已同步" not in m and "添加商品后自动采集公开评论" in m,
            )
            pg.close()

            # 2) 收集中卖家 (tok_col)
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            pg.on("pageerror", lambda e: errs.append(str(e)))
            route_api_to(pg, empty_origin, bearer_token="tok_col")
            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1800)
            m = pg.locator("main").inner_text()
            runner.check(
                "收集中：显示收集进度",
                "正在收集第一批评论" in m
                and "已监测 1 个商品" in m
                and pg.locator("[data-state=computing]").count() == 1,
            )
            _maybe_shot(pg, shots, "13_收集中_总览.png")
            pg.close()

            # 3) 已就绪卖家 (默认后端 8787)
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1800)
            m = pg.locator("main").inner_text()
            runner.check(
                "已接入：标题与三层聚焦照常",
                "WarmSprout · 客户声音总览" in m
                and "1. 现在要你处理" in m
                and "还没有接入" not in m
                and pg.get_by_role("group", name="角色视角切换").count() == 1,
            )
            pg.locator("button.card-link-btn").first.click()
            pg.wait_for_timeout(500)
            runner.check("已接入：卡片照常打开交接抽屉", pg.get_by_role("dialog").count() == 1)
            pg.goto(f"{base_url}/#/connectors")
            pg.wait_for_timeout(1500)
            runner.check("已接入：连接页显示公开评论真实条数", "公开评论 " in pg.locator("main").inner_text() and "添加商品后自动采集" not in pg.locator("main").inner_text())
            browser.close()

    runner.check("页面无脚本错误", not errs, errs)
    return runner.summary()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run first-use states browser E2E check.")
    parser.add_argument("--base", default=DEFAULT_BASE_URL)
    parser.add_argument("--empty-api", default="", help="Optional running empty_server origin; auto-started if omitted.")
    parser.add_argument("--screenshots-dir", default="", help="Optional folder to save verification screenshots.")
    args = parser.parse_args()
    return run(args.base.rstrip("/"), args.empty_api, args.screenshots_dir)


if __name__ == "__main__":
    sys.exit(main())
