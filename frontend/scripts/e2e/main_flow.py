#!/usr/bin/env python3
"""Main seller workflow browser E2E check (13 checks)."""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request

from playwright.sync_api import sync_playwright

from _common import CheckRunner, DEFAULT_API_URL, DEFAULT_BASE_URL, DEV_TOKEN


def run(base_url: str = DEFAULT_BASE_URL, api_url: str = DEFAULT_API_URL) -> int:
    runner = CheckRunner()
    errors, bad = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1440, "height": 900})
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("response", lambda r: bad.append(f"{r.status} {r.url}") if "/api/v1/" in r.url and r.status >= 400 else None)

        def toast() -> str:
            return pg.locator(".toast").inner_text() if pg.locator(".toast").count() else ""

        # 1 连接
        pg.goto(f"{base_url}/#/connectors")
        pg.wait_for_timeout(1500)
        m = pg.locator("main").inner_text()
        runner.check("连接页：平台与状态", "Shopify" in m and "已连接" in m and "Amazon" in m)

        # 2 总览
        pg.get_by_role("navigation", name="主导航").get_by_role("button", name="总览").click()
        pg.wait_for_timeout(1500)
        m = pg.locator("main").inner_text()
        runner.check("总览：三层聚焦与真实统计", "1. 现在要你处理" in m and "2. 值得抓住的机会" in m and "扩展能力" in m, m[:80])
        pg.locator("button.card-link-btn:has-text('核验并交给专家')").first.click()
        pg.wait_for_timeout(500)
        pg.locator("[data-testid='drawer-next-handoff-btn']").click()
        pg.wait_for_timeout(200)
        pg.locator("[data-testid='drawer-confirm-handoff-btn']").click()
        pg.wait_for_timeout(1500)
        t = toast()
        runner.check("总览：打包交给专家成功", "已打包交给" in t, t)

        # 3 商品
        pg.get_by_role("navigation", name="主导航").get_by_role("button", name="商品").click()
        pg.wait_for_timeout(1500)
        pg.get_by_role("tab", name="1+10 竞品矩阵").click()
        pg.wait_for_timeout(300)
        pg.locator("button.matrix-cell-btn").first.click()
        pg.wait_for_timeout(400)
        runner.check("商品：矩阵单元格打开原话", pg.get_by_role("dialog").count() == 1)
        pg.keyboard.press("Escape")
        pg.goto(f"{base_url}/#/products/prod_ws_01")
        pg.wait_for_timeout(1500)
        runner.check("商品详情：健康分与主题", "健康分" in pg.locator("main").inner_text())

        # 4 查数
        pg.get_by_role("navigation", name="主导航").get_by_role("button", name="查数").click()
        pg.wait_for_timeout(1800)
        before = re.search(r"今日剩余\s*(\d+)\s*/", pg.locator("main").inner_text())
        req = urllib.request.Request(
            f"{api_url}/api/v1/workbench/query/quota",
            headers={"Authorization": f"Bearer {DEV_TOKEN}"},
        )
        srv = json.load(urllib.request.urlopen(req))
        runner.check(
            "查数：进入页面即显示服务端剩余次数",
            bool(before and int(before.group(1)) == srv["remaining"]),
            f"page {before and before.group(1)} server {srv['remaining']}",
        )
        pg.get_by_label("输入查数问题").fill("暖芽 Pro 德国站渗漏原话有哪些")
        pg.get_by_label("输入查数问题").press("Enter")
        pg.wait_for_timeout(2000)
        m = pg.locator("main").inner_text()
        after = re.search(r"今日剩余\s*(\d+)\s*/", m)
        runner.check(
            "查数：返回原话且剩余次数减 1",
            bool(before and after and int(after.group(1)) == int(before.group(1)) - 1 and "命中" in m),
            f"{before and before.group(1)} -> {after and after.group(1)}",
        )

        # 5 报告（在报告中心右侧工作台直接配置并生成）
        pg.get_by_role("navigation", name="主导航").get_by_role("button", name="报告").click()
        pg.wait_for_timeout(1200)
        if pg.get_by_role("button", name="新建报告").count() > 0:
            pg.get_by_role("button", name="新建报告").first.click()
            pg.wait_for_timeout(300)
        pg.locator("[data-template-code='1']").first.click()
        pg.wait_for_timeout(300)
        pg.get_by_role("button", name="确认规划并生成报告").click()
        try:
            pg.wait_for_url(re.compile(r"#/reports\?id=rpt_"), timeout=30000)
            ok = True
        except Exception as exc:
            ok = False
            print(exc, flush=True)
        pg.wait_for_timeout(2000)
        m = pg.locator("main").inner_text()
        runner.check("报告：报告中心 2 步生成并直接打开六段正文", ok and "结论摘要" in m, pg.url)

        # 6 效果回看
        pg.get_by_role("navigation", name="主导航").get_by_role("button", name="效果回看").click()
        pg.wait_for_timeout(1500)
        m = pg.locator("main").inner_text()
        runner.check("效果回看：刚交接的事项出现", "已派发 · 待专家接单" in m or "专家已接收" in m, m[:120])

        # 7 Sage App 专家（授权弹窗）
        pg.get_by_role("button", name=re.compile("Sage App 专家")).first.click()
        pg.wait_for_timeout(400)
        dlg = pg.get_by_role("dialog")
        runner.check("Sage App 专家：授权弹窗打开", dlg.count() == 1 and "授权" in dlg.inner_text())
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(300)
        runner.check("Sage App 专家：Esc 关闭", pg.get_by_role("dialog").count() == 0)
        browser.close()

    runner.check("全程无前端报错", not errors, errors)
    runner.check("全程无接口 4xx/5xx", not bad, bad)
    return runner.summary()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run main seller workflow E2E check.")
    parser.add_argument("--base", default=DEFAULT_BASE_URL)
    parser.add_argument("--api", default=DEFAULT_API_URL)
    args = parser.parse_args()
    return run(args.base.rstrip("/"), args.api.rstrip("/"))


if __name__ == "__main__":
    sys.exit(main())
