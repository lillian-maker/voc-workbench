#!/usr/bin/env python3
"""Cross-page numeric consistency browser check (D11, 11 checks)."""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request

from playwright.sync_api import sync_playwright

from _common import CheckRunner, DEFAULT_API_URL, DEFAULT_BASE_URL, DEV_TOKEN


def run(base_url: str = DEFAULT_BASE_URL, api_url: str = DEFAULT_API_URL) -> int:
    headers = {"Authorization": f"Bearer {DEV_TOKEN}", "Content-Type": "application/json"}

    def api(path: str, body=None):
        req = urllib.request.Request(
            api_url + path,
            data=json.dumps(body).encode("utf-8") if body is not None else None,
            headers=headers,
            method="POST" if body is not None else "GET",
        )
        return json.load(urllib.request.urlopen(req))

    fmt = lambda v: "0.0" if v == 0 else f"{v:+.1f}"
    view = api("/api/v1/workbench/products")
    own = next(p for p in view["own_products"] if p["product_id"] == "prod_ws_01")
    nps_str = fmt(own["nps_estimate"])
    lo_str = fmt(own["nps_ci"][0])
    hi_str = fmt(own["nps_ci"][1])
    hs_str = str(own["health_score"])
    print("API:", "NPS", nps_str, "CI", lo_str, hi_str, "health", hs_str, "samples", own["samples"], flush=True)

    runner = CheckRunner()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page()
        pg.goto(f"{base_url}/#/workbench")
        pg.wait_for_timeout(1500)
        kpi_nps = pg.locator(".kpi-pulse-tile", has_text="估算 NPS").first
        kpi_nps_text = kpi_nps.inner_text()
        # Boss lens hides 95% CI on KPI 3; Product lens exposes NPS 95% CI on its Sample & Stat KPI tile
        pg.get_by_role("group", name="角色视角切换").get_by_role("button", name="产品").click()
        pg.wait_for_timeout(200)
        kpi_stat_prod_text = pg.locator(".kpi-pulse-tile", has_text="可计数样本").first.inner_text()
        pg.get_by_role("group", name="角色视角切换").get_by_role("button", name="老板").click()
        pg.wait_for_timeout(200)
        runner.check(
            "overview NPS KPI tile = API (老板隐藏区间、产品显式展示 95% 置信区间)",
            nps_str in kpi_nps_text
            and "95%" not in kpi_nps_text
            and (
                f"95% 置信区间 {lo_str} 至 {hi_str}" in kpi_stat_prod_text
                or f"95% 区间 {lo_str}~{hi_str}" in kpi_stat_prod_text
            ),
            f"boss={kpi_nps_text.replace(chr(10), ' ')[:90]} | prod={kpi_stat_prod_text.replace(chr(10), ' ')[:100]}",
        )
        kpi_nps.click()
        pg.wait_for_timeout(1500)
        runner.check(
            "NPS KPI tile opens own product",
            pg.url.endswith("#/products/prod_ws_01") and "健康分" in pg.locator("main").inner_text(),
            pg.url,
        )
        hs_1dp = f"{float(own['health_score']):.1f}"
        main_text = pg.locator("main").inner_text()
        runner.check("product header health = API", f"健康分 {hs_1dp}" in main_text or f"健康分" in main_text and hs_1dp in main_text)

        pg.get_by_role("tab", name="口碑与履约").click()
        pg.wait_for_timeout(400)
        if pg.get_by_role("button", name="展开 95% 置信区间与公式明细").count() > 0:
            pg.get_by_role("button", name="展开 95% 置信区间与公式明细").click()
            pg.wait_for_timeout(200)
        main_text = pg.locator("main").inner_text()
        runner.check("product NPS tab = API", nps_str in main_text and f"95% 置信区间 {lo_str} 至 {hi_str}" in main_text)
        runner.check("product logistics tab = 未接入", "未接入仓储履约与承运商物流追踪数据" in main_text)

        pg.goto(f"{base_url}/#/connectors")
        pg.wait_for_timeout(1200)
        pg.get_by_role("tab", name=re.compile("扩展能力")).click()
        pg.wait_for_timeout(300)
        ext_txt = pg.locator("main").inner_text()
        runner.check("connectors extended logistics = 未接入", "物流与包装破损" in ext_txt and "未接入" in ext_txt)
        pg.locator("button:has-text('查看示例效果')").first.click()
        pg.wait_for_selector("[role=dialog]", timeout=5000)
        dlg_txt = pg.locator("[role=dialog]").inner_text()
        runner.check("sample preview modal labelled", "示例数据" in dlg_txt and "不计入" in dlg_txt)
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(200)

        pg.goto(f"{base_url}/#/products")
        pg.wait_for_timeout(1500)
        row = pg.locator("tr", has_text=own["title"]).first.inner_text()
        runner.check("products list row health & NPS = API", hs_1dp in row and nps_str in row, row.replace("\n", " | ")[:160])

        rep = api("/api/v1/workbench/reports/generate", {"template_code": 3, "tier": "标准"})
        pg.goto(f"{base_url}/#/reports?report={rep['report_id']}")
        pg.wait_for_timeout(2000)
        main_text = pg.locator("main").inner_text()
        runner.check(
            "report summary NPS = API",
            f"推荐意愿估算为 {nps_str}" in main_text and f"95% 置信区间 {lo_str} 至 {hi_str}" in main_text,
        )
        runner.check("report finding NPS = API", nps_str in main_text)
        browser.close()

    return runner.summary()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run cross-page numeric consistency browser check.")
    parser.add_argument("--base", default=DEFAULT_BASE_URL)
    parser.add_argument("--api", default=DEFAULT_API_URL)
    args = parser.parse_args()
    return run(args.base.rstrip("/"), args.api.rstrip("/"))


if __name__ == "__main__":
    sys.exit(main())
