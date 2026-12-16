#!/usr/bin/env python3
"""D15 browser E2E: empty workspace (tok_new) paste-link onboarding -> overview collecting state."""

from __future__ import annotations

import argparse
import json
import sys

from playwright.sync_api import sync_playwright

from _common import CheckRunner, DEFAULT_BASE_URL, ephemeral_backend, route_api_to
from empty_server import EMPTY_TOKENS, setup_empty_tenants


def run(base_url: str = DEFAULT_BASE_URL) -> int:
    runner = CheckRunner()
    errs = []
    events_sent = []

    with ephemeral_backend(tokens=EMPTY_TOKENS, setup_db=setup_empty_tenants) as (empty_origin, _, _):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            pg.on("pageerror", lambda e: errs.append(str(e)))

            def on_resp(r):
                if r.url.endswith("/api/v1/workbench/events"):
                    body = json.loads(r.request.post_data or "{}")
                    events_sent.append((body.get("event_name"), body.get("props"), r.status))

            pg.on("response", on_resp)
            route_api_to(pg, empty_origin, bearer_token="tok_new")

            # 1) Start on overview -> 未接入
            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1500)
            m = pg.locator("main").inner_text()
            runner.check(
                "起点：空工作区总览显示未接入",
                "还没有接入你的商品数据" in m and pg.locator("[data-state=not_connected]").count() == 1,
            )

            # 2) Enter onboarding via primary CTA
            pg.get_by_role("button", name="贴商品链接开始").click()
            pg.wait_for_timeout(1000)
            runner.check("进入首次使用页", pg.url.endswith("#/onboarding"), pg.url)

            # 3) Invalid link shows clear prompt
            url_input = pg.get_by_label("粘贴本品商品链接或 Amazon ASIN")
            url_input.fill("https://example.com/not-a-product")
            pg.get_by_role("button", name="识别商品链接").click()
            pg.wait_for_timeout(600)
            alert_text = pg.get_by_role("alert").first.inner_text() if pg.get_by_role("alert").count() else ""
            runner.check("无效链接给出明确提示", "暂不支持" in alert_text or "链接" in alert_text, alert_text)

            # 4) Valid Amazon link recognized (and test Shopify/Walmart via competitors)
            url_input.fill("https://www.amazon.de/WarmSprout-Mini/dp/B0NEW88776")
            pg.get_by_role("button", name="识别商品链接").click()
            pg.wait_for_timeout(800)
            m = pg.locator("main").inner_text()
            runner.check(
                "有效 Amazon 链接识别站点与 ASIN",
                "已识别" in m and "amazon.de" in m and "B0NEW88776" in m,
            )
            pg.get_by_label("所属品类").fill("母婴喂养")

            # 5) Add 3 competitors across Amazon, Shopify, Walmart
            pg.get_by_label("竞品 1 商品链接").fill("B0CMP11111")
            pg.get_by_label("竞品 2 商品链接").fill("https://rival-brand.myshopify.com/products/travel-warmer")
            pg.get_by_label("竞品 3 商品链接").fill("https://www.walmart.com/ip/Rival-Warmer/998877665")

            # 6) Choose 1 of 4 primary goals
            pg.get_by_role("radio", name="降低无故障退货与客服高频重复咨询").click()
            pg.wait_for_timeout(200)

            # 7) Submit -> auto-switches to overview and emits wb_onboard_submit with exact 3 props
            pg.get_by_role("button", name="提交并开始收集").click()
            pg.wait_for_url("**/#/workbench", timeout=8000)
            pg.wait_for_timeout(1500)
            runner.check("提交后自动切换到总览", pg.url.endswith("#/workbench"), pg.url)

            m = pg.locator("main").inner_text()
            runner.check(
                "总览从「未接入」变为「收集中」并显示 4 个监测商品",
                "正在收集第一批评论" in m
                and "已监测 4 个商品" in m
                and pg.locator("[data-state=computing]").count() == 1,
                m[:180],
            )

            onboard_evts = [(p, st) for name, p, st in events_sent if name == "wb_onboard_submit"]
            runner.check(
                "上报 wb_onboard_submit 且仅含 platform/goal_type/competitor_count",
                len(onboard_evts) == 1
                and onboard_evts[0][1] == 202
                and onboard_evts[0][0] == {"platform": "amazon", "goal_type": "returns_service", "competitor_count": 3},
                onboard_evts,
            )

            # 8) Re-visiting onboarding shows real progress (0 / 4) and saved goal
            pg.goto(f"{base_url}/#/onboarding")
            pg.wait_for_timeout(1200)
            m = pg.locator("main").inner_text()
            runner.check(
                "回访首次使用页显示按真实评论数计算的进度 (0 / 4)",
                "已处理 0 / 4 款商品" in m and "B0NEW88776" in m and "998877665" in m,
                m[:200],
            )
            browser.close()

    runner.check("D15 全程无脚本错误", not errs, errs)
    return runner.summary()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run D15 real onboarding browser E2E check.")
    parser.add_argument("--base", default=DEFAULT_BASE_URL)
    args = parser.parse_args()
    return run(args.base.rstrip("/"))


if __name__ == "__main__":
    sys.exit(main())
