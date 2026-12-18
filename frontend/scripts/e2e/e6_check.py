#!/usr/bin/env python3
"""E6 browser E2E: subscription tier display, first-report-free flow, price_catalog quotes, and zero-charge breaker."""

from __future__ import annotations

import argparse
import sys

from playwright.sync_api import sync_playwright

from _common import CheckRunner, DEFAULT_BASE_URL, ensure_repo_on_path, ephemeral_backend, route_api_to

ensure_repo_on_path()
from backend.reports.engine import get_workspace_billing_summary


def _setup_billing_db(db) -> None:
    # Configure non-zero price in price_catalog to prove UI & billing read strictly from catalog
    with db.transaction():
        db.execute(
            "UPDATE price_catalog SET credits_price = 45, usd_cost_cap = 10.0 WHERE sku_code = 'report_template_3'"
        )
        db.execute(
            "UPDATE price_catalog SET credits_price = 60, usd_cost_cap = 3.0 WHERE sku_code = 'report_template_4'"
        )


def run(base_url: str = DEFAULT_BASE_URL) -> int:
    runner = CheckRunner()
    errs = []
    tokens = {
        "tok_e6": {
            "tenant_id": "tenant_ws",
            "workspace_id": "ws_main",
            "user_id": "user_owner",
            "role": "admin",
        }
    }

    with ephemeral_backend(tokens=tokens, setup_db=_setup_billing_db) as (api_origin, _, db):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            pg = ctx.new_page()
            pg.on("pageerror", lambda e: errs.append(str(e)))
            route_api_to(pg, api_origin, "tok_e6")

            pg.goto(f"{base_url}/#/workbench/new?template=3")
            pg.wait_for_timeout(1500)
            body = pg.locator("main").inner_text()

            runner.check(
                "E6 规划卡：显示当前订阅档位（成长版）与试用首份免扣点数徽章",
                "当前订阅：成长版" in body and "试用首份免扣点数" in body,
            )
            runner.check(
                "E6 报价：目录价 45 点但首份仍显试用首份免扣点数（0 点）",
                "试用首份免扣点数（0 点）" in body,
            )

            # Generate 1st report -> should be free
            pg.get_by_role("button", name="确认规划并生成报告").click()
            pg.wait_for_timeout(1800)
            full_text = pg.locator("body").inner_text()
            summary1 = get_workspace_billing_summary(db, "tenant_ws", "ws_main")
            runner.check(
                "E6 首份报告：生成成功提示首份试用免扣点数且后端实际扣 0 点",
                "首份试用免扣点数" in full_text
                and summary1["published_reports_count"] == 1
                and summary1["total_credits_charged"] == 0
                and not summary1["first_report_free_available"],
                f"summary={summary1['published_reports_count']}/{summary1['total_credits_charged']}",
            )

            # Switch back to template workspace; UI now shows live catalog price (45 点) and hides free badge
            pg.get_by_role("button", name="新建深度报告").click()
            pg.wait_for_timeout(600)
            body2 = pg.locator("main").inner_text()
            runner.check(
                "E6 第二份报价：实时展示 price_catalog 目录价 45 点（无硬编码）",
                "预计消耗 45 点（超预算不扣费）" in body2 and "试用首份免扣点数（0 点）" not in body2,
            )

            # Generate 2nd report -> should charge 45 credits
            pg.get_by_role("button", name="确认规划并生成报告").click()
            pg.wait_for_timeout(1800)
            summary2 = get_workspace_billing_summary(db, "tenant_ws", "ws_main")
            runner.check(
                "E6 第二份报告：按 price_catalog 准确扣取 45 点",
                summary2["published_reports_count"] == 2 and summary2["total_credits_charged"] == 45,
                f"charged={summary2['total_credits_charged']}",
            )

            # Switch to template 4 (usd_cost_cap = 3.0) -> 全量 tier ($4.20) is disabled cleanly
            pg.locator("[data-template-code='4']").get_by_role("button", name="竞品动态与情绪周报", exact=True).click()
            pg.wait_for_timeout(400)
            full_tier_btn = pg.locator("button.card:has-text('全量')").first
            runner.check(
                "E6 预算闸门：超美元上限的全量档位在界面上明确禁用",
                full_tier_btn.is_disabled() and "本报告不提供此档位" in full_tier_btn.inner_text(),
            )

            runner.check("E6 浏览器无未捕获脚本报错", not errs, "; ".join(errs[:3]))
            ctx.unroute_all(behavior="ignoreErrors")
            ctx.close()
            browser.close()

    return runner.summary()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=DEFAULT_BASE_URL)
    args = parser.parse_args()
    sys.exit(run(args.base))
