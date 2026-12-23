#!/usr/bin/env python3
"""Product telemetry browser E2E check (E7)."""

from __future__ import annotations

import argparse
import json
import sys

from playwright.sync_api import sync_playwright

from _common import CheckRunner, DEFAULT_BASE_URL, ensure_repo_on_path, ephemeral_backend, route_api_to


def run(base_url: str = DEFAULT_BASE_URL) -> int:
    ensure_repo_on_path()
    from backend.core.events import internal_metrics

    runner = CheckRunner()
    sent = []

    with ephemeral_backend() as (api_origin, _, db):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            route_api_to(pg, api_origin)

            def on_resp(r):
                if r.url.endswith("/api/v1/workbench/events"):
                    payload = json.loads(r.request.post_data or "{}")
                    sent.append((payload.get("event_name"), r.status))

            pg.on("response", on_resp)
            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1400)
            pg.get_by_role("group", name="角色视角切换").get_by_role("button", name="产品").click()
            pg.get_by_role("group", name="角色视角切换").get_by_role("button", name="产品").click()  # same lens: no dup

            pg.locator("button.card-link-btn").first.click()
            pg.wait_for_timeout(500)
            pg.get_by_role("button", name="纠正标签").click()
            pg.wait_for_timeout(600)
            drawer_status = pg.get_by_role("dialog").get_by_role("status").inner_text()
            confirm_disabled = pg.get_by_role("button", name="确认原因").is_disabled()
            runner.check("抽屉纠正标签返回确认状态且按钮锁定", bool(drawer_status) and confirm_disabled, drawer_status)
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(300)

            pg.goto(f"{base_url}/#/products")
            pg.wait_for_timeout(1500)
            pg.get_by_role("tab", name="1+10 竞品矩阵").click()
            pg.wait_for_timeout(300)
            pg.locator("button.matrix-cell-btn").first.click()
            pg.wait_for_timeout(500)
            dlg = pg.get_by_role("dialog")
            btn_texts = dlg.get_by_role("group", name="对这条判断的反馈").get_by_role("button").all_inner_texts()
            runner.check("矩阵原话弹窗仅展示纠正标签按钮", btn_texts == ["纠正标签"], btn_texts)
            dlg.get_by_role("button", name="纠正标签").click()
            pg.wait_for_timeout(600)
            cell_status = dlg.get_by_role("status").inner_text()
            runner.check("矩阵原话弹窗纠正标签生效", bool(cell_status), cell_status)
            pg.keyboard.press("Escape")

            pg.goto(f"{base_url}/#/onboarding")
            pg.wait_for_timeout(800)
            pg.get_by_label("粘贴本品商品链接或 Amazon ASIN").fill("https://www.amazon.com/dp/B0WS000001")
            pg.get_by_role("button", name="识别商品链接").click()
            pg.wait_for_timeout(600)
            pg.get_by_role("radio", name="降低无故障退货与客服高频重复咨询").click()
            pg.get_by_role("button", name="提交并开始收集").click()
            pg.wait_for_timeout(1500)

            browser.close()

        names = [name for name, status in sent if status in (200, 201, 202)]
        runner.check("事件接口均返回 202", all(status == 202 for _, status in sent) and len(sent) > 0, sent)
        runner.check("总览曝光事件已上报", "wb_home_view" in names, names)
        runner.check("视角切换事件去重只记 1 次", names.count("wb_lens_switch") == 1, names)
        runner.check("抽屉与弹窗打开事件已上报", names.count("wb_evidence_drawer_open") >= 2, names)
        runner.check("真实提交建档触发 wb_onboard_submit", "wb_onboard_submit" in names, names)

        metrics = internal_metrics(db)
        runner.check("内部指标统计已记录纠正结论 >= 2", metrics["corrected_claims"] >= 2, metrics["corrected_claims"])

    return runner.summary()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run product telemetry browser E2E check.")
    parser.add_argument("--base", default=DEFAULT_BASE_URL)
    args = parser.parse_args()
    return run(args.base.rstrip("/"))


if __name__ == "__main__":
    sys.exit(main())
