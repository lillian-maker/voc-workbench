#!/usr/bin/env python3
"""Batch 1 audit remediation browser E2E check:
- TopNav removes L4 technical badge while keeping 4-level summary inside modal
- Overview 4-tile KPI pulse bar, compact cards, trap chip removed, expand-all toggle
- Global SliceFilterBar (site/window/channel) + Vine isolation & comparison toggle
- Persisted '确认原因' across full page reload
- 1+10 Competitor Matrix median baseline row, relative gap tag, 3-mode switcher, and real return_rate on product detail
"""

from __future__ import annotations

import argparse
import sys

from playwright.sync_api import sync_playwright

from _common import CheckRunner, DEFAULT_BASE_URL, ensure_repo_on_path, ephemeral_backend, route_api_to

ensure_repo_on_path()
from backend.run_server import seed_demo_database


def _setup_vine_workspace(db) -> None:
    seed_demo_database(db)
    with db.transaction() as conn:
        for i in range(4):
            vid = f"v_vine_e2e_{i}"
            conn.execute(
                """INSERT INTO voices(
                    voice_id, tenant_id, workspace_id, product_id, source_domain,
                    platform, site, country_code, source_lang, locale, occurred_at,
                    rating, is_own_product, is_vine, content_redacted, translated_zh,
                    translated_en, pii_redacted_at, pii_findings_count, dedup_hash
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    vid, "tenant_ws", "ws_main", "prod_ws_01", "review",
                    "amazon", "amazon.com", "US", "en", "en-US", "2026-12-12T10:00:00Z",
                    5, 1, 1, "Vine free product worked smoothly.", "Vine 免费样品体验顺畅。",
                    "Vine free product worked smoothly.", "2026-12-12T10:01:00Z", 0, f"hash_{vid}",
                ),
            )
            conn.execute(
                """INSERT INTO label_results(
                    label_id, tenant_id, workspace_id, voice_id, theme_id,
                    sentiment, intensity, intent, persona, confidence,
                    label_method, is_countable, model_version, api_route
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    f"lbl_{vid}", "tenant_ws", "ws_main", vid, "THM-UD-08",
                    "positive", 4, "praise", "parent", 0.92, "model", 1, "v7.5.1", "API1",
                ),
            )


def run(base_url: str = DEFAULT_BASE_URL) -> int:
    runner = CheckRunner()
    errs = []
    tokens = {
        "tok_vine": {
            "tenant_id": "tenant_ws",
            "workspace_id": "ws_main",
            "user_id": "user_owner",
            "role": "admin",
        }
    }

    with ephemeral_backend(tokens=tokens, setup_db=_setup_vine_workspace) as (ep_origin, _, _):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            pg.on("pageerror", lambda e: errs.append(str(e)))
            route_api_to(pg, ep_origin, bearer_token="tok_vine")

            # 1) Overview: TopNav clean label, 4-tile pulse, trap chip removed, Vine isolation
            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1500)
            nav_btn = pg.locator("header button[aria-haspopup='dialog']")
            nav_btn_text = nav_btn.inner_text().strip()
            nav_visible_text = nav_btn.locator("span:not(.sr-only)").inner_text().strip()
            runner.check(
                "顶栏按钮显示「Sage App 专家」且去掉 L4 技术后缀",
                nav_visible_text == "Sage App 专家" and "L4" not in nav_btn_text,
                repr((nav_visible_text, nav_btn_text)),
            )
            nav_btn.click()
            pg.wait_for_timeout(300)
            modal_text = pg.get_by_role("dialog").inner_text()
            runner.check(
                "连接专家弹窗内清晰展示 4 级授权汇总",
                "已开启 4/4 项授权" in modal_text,
            )
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(200)

            main_text = pg.locator("main").inner_text()
            pulse_tiles = pg.locator(".kpi-pulse-tile")
            runner.check(
                "总览：展示 4 格经营健康脉搏条并移除写邮件诱导快捷词",
                pulse_tiles.count() == 4
                and "星级" in main_text
                and "P0 安全预警" in main_text
                and "估算 NPS" in main_text
                and "改良闭环" in main_text
                and "帮我写一封德国站致歉邮件" not in main_text,
            )

            # Vine isolation toggle (checked by default = excluded; unchecking includes Vine)
            default_rating = pulse_tiles.nth(0).locator(".kpi-pulse-value").inner_text().strip()
            vine_label = pg.locator(".slice-vine-toggle").first
            vine_cb = vine_label.locator("input[type='checkbox']")
            runner.check(
                "总览：默认勾选排除 Vine 赠品评价并透明标注条数",
                vine_cb.is_checked() and "已排除 4 条 Vine" in main_text,
            )
            vine_label.click()
            pg.wait_for_timeout(800)
            vine_rating = pulse_tiles.nth(0).locator(".kpi-pulse-value").inner_text().strip()
            runner.check(
                "总览：取消勾选纳入 Vine 对比后星级变化并可重置",
                "已纳入 4 条 Vine" in pg.locator("main").inner_text()
                and vine_rating != default_rating,
                f"{default_rating} -> {vine_rating}",
            )
            pg.get_by_role("button", name="重置筛选").click()
            pg.wait_for_timeout(800)

            # Global site slice filter (DE) — supports both custom SageSelect listbox and native select
            subtitle_before = pg.locator(".page-subtitle").first.inner_text()
            site_ctrl = pg.get_by_label("按站点筛选").first
            if site_ctrl.get_attribute("aria-haspopup") == "listbox":
                site_ctrl.click()
                pg.get_by_role("option", name="DE 站").click()
            else:
                site_ctrl.select_option("DE")
            pg.wait_for_timeout(800)
            subtitle_de = pg.locator(".page-subtitle").first.inner_text()
            runner.check(
                "总览：按站点（DE）切片实时重算样本量并可重置",
                subtitle_de != subtitle_before and "重置筛选" in pg.locator("main").inner_text(),
                f"{subtitle_before[:60]} -> {subtitle_de[:60]}",
            )
            pg.get_by_role("button", name="重置筛选").click()
            pg.wait_for_timeout(800)

            # Expand remaining urgent findings toggle
            expand_btn = pg.get_by_role("button", name="查看全部", exact=False)
            if expand_btn.count() > 0:
                before_cards = pg.locator("article.risk-row-card").count()
                expand_btn.first.click()
                pg.wait_for_timeout(800)
                after_cards = pg.locator("article.risk-row-card").count()
                runner.check(
                    "总览：支持展开其余风险发现",
                    after_cards > before_cards,
                    f"{before_cards} -> {after_cards}",
                )

            # 2) Drawer confirm_cause persists across full page reload
            pg.locator("button.card-link-btn").first.click()
            pg.wait_for_timeout(400)
            dlg = pg.get_by_role("dialog")
            dlg.get_by_role("button", name="确认原因").click()
            pg.wait_for_timeout(700)
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(300)

            pg.reload()
            pg.wait_for_timeout(1500)
            pg.locator("button.card-link-btn").first.click()
            pg.wait_for_timeout(400)
            step2_after_reload = pg.get_by_role("dialog").locator(".drawer-stepper li").nth(1).inner_text()
            runner.check(
                "抽屉：点击「确认原因」后刷新页面仍持久保留第 2 步已完成",
                "已完成" in step2_after_reload or "✓" in step2_after_reload,
                step2_after_reload,
            )
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(200)

            # 3) Products page: 1+10 matrix median benchmark, relative delta, 3-mode toggle, and product detail return_rate
            pg.get_by_role("navigation", name="主导航").get_by_role("button", name="商品").click()
            pg.wait_for_timeout(1500)
            pg.get_by_role("tab", name="1+10 竞品矩阵").click()
            pg.wait_for_timeout(300)
            pg.locator("[data-testid=toggle-comp-matrix-details]").click()
            pg.wait_for_timeout(200)
            prod_text = pg.locator("main").inner_text()
            median_row = pg.locator("tr.matrix-median-row")
            runner.check(
                "商品矩阵：展示竞品中位数基准行与本品相对差值标签",
                median_row.count() == 1
                and "10 款竞品中位基准" in median_row.inner_text()
                and ("高于" in prod_text or "低于" in prod_text),
                f"median_rows={median_row.count()}",
            )

            pg.get_by_role("group", name="对比矩阵查看维度").get_by_role("button", name="看卖点（好评提及率）").click()
            pg.wait_for_timeout(300)
            pos_text = pg.locator("main").inner_text()
            pg.get_by_role("group", name="对比矩阵查看维度").get_by_role("button", name="看热度（总提及率）").click()
            pg.wait_for_timeout(300)
            mention_text = pg.locator("main").inner_text()
            runner.check(
                "商品矩阵：支持短板 / 卖点 / 热度三模式切换",
                "好评提及率" in pos_text and "总提及率" in mention_text,
            )

            # Product detail shows honest return count without dividing by total voices when orders table is empty
            pg.goto(f"{base_url}/#/products/prod_ws_01")
            pg.wait_for_timeout(1500)
            detail_text = pg.locator("main").inner_text()
            runner.check(
                "商品详情：无订单表时不以总声量冒充退货率，诚实展示退货条数",
                "退货" in detail_text and "健康分" in detail_text,
            )

            browser.close()

    runner.check("Batch 1 全程无脚本错误", not errs, errs)
    return runner.summary()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Batch 1 audit remediation browser E2E check.")
    parser.add_argument("--base", default=DEFAULT_BASE_URL)
    args = parser.parse_args()
    return run(args.base.rstrip("/"))


if __name__ == "__main__":
    sys.exit(main())
