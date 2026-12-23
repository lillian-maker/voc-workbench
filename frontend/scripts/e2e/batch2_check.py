#!/usr/bin/env python3
"""Batch 2 audit remediation browser E2E check:
- 3-Tab FindingDrawer + sub-issues + real inline human label correction write-back + cause memo snapshot
- Master-Detail ActionsPage with action-specific attribution, before/after quotes, null empty weeks, and plain business labels (no DiD/ITS jargon)
- Decoupled Query Lab with multi-filter quote search & CSV export
- Reports Center streamlined 2-step generator + clickable 6-section TOC
- ProductDetail 4-tab consolidation + filterable quote library
- ConnectorsPage top Data Coverage & Capability Unlock Panel
"""

from __future__ import annotations

import argparse
import re
import sys

from playwright.sync_api import sync_playwright

from _common import CheckRunner, DEFAULT_BASE_URL, ensure_repo_on_path, ephemeral_backend, route_api_to

ensure_repo_on_path()
from backend.run_server import seed_demo_database


def run(base_url: str = DEFAULT_BASE_URL) -> int:
    runner = CheckRunner()
    errs = []
    tokens = {
        "tok_b2": {
            "tenant_id": "tenant_ws",
            "workspace_id": "ws_main",
            "user_id": "user_owner",
            "role": "admin",
        }
    }

    with ephemeral_backend(tokens=tokens, setup_db=seed_demo_database) as (ep_origin, _, db):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            pg.on("pageerror", lambda e: errs.append(str(e)))
            route_api_to(pg, ep_origin, bearer_token="tok_b2")

            # 1) Overview + 3-Tab Drawer + inline human label correction + cause memo handoff
            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1500)
            ov_text = pg.locator("main").inner_text()
            runner.check(
                "总览：展示竞品短板反击机会或排序依据",
                "竞品短板反击" in ov_text
                or "纯净差异化优势" in ov_text
                or "纯净正向" in ov_text
                or "一星差评占比高" in ov_text
                or "高频负面集中" in ov_text,
            )

            pg.locator("button.card-link-btn").first.click()
            pg.wait_for_timeout(400)
            dlg = pg.get_by_role("dialog")
            tab_labels = dlg.locator("[role='tab']").all_inner_texts()
            dlg_text = dlg.inner_text()
            # PRD P1-7 strict sub-cluster threshold: themes < 5 voices suppress sub-issues; >= 5 voice themes display them.
            sub_ok = "高频具体子问题拆解" in dlg_text or dlg.locator("[data-testid='drawer-sub-issues']").count() == 0
            runner.check(
                "抽屉：升级为 3 页签并遵循子问题展示门槛",
                len(tab_labels) == 3
                and tab_labels[0] == "概览与趋势"
                and tab_labels[1].startswith("原话核验")
                and tab_labels[2] == "交接任务包"
                and sub_ok,
                tab_labels,
            )

            # Switch to Tab 2 -> real human label correction write-back
            dlg.get_by_role("tab", name=re.compile("^原话核验")).click()
            pg.wait_for_timeout(300)
            dlg.get_by_role("button", name="人工纠正标签").first.click()
            pg.wait_for_timeout(500)
            dlg.get_by_label("选择正确主题").first.select_option("THM-PQ-09")
            dlg.get_by_label("选择情感极性").first.select_option("positive")
            dlg.get_by_role("button", name="保存并重算指标").first.click()
            pg.wait_for_timeout(800)
            human_rows = db.fetch_all("SELECT label_id FROM label_results WHERE label_method = 'human' AND is_countable = 1")
            runner.check(
                "抽屉：人工纠正标签真实回写数据库（label_method='human'）",
                len(human_rows) >= 1 and "已人工改判为" in dlg.inner_text(),
                f"human_rows={len(human_rows)}",
            )

            # Switch to Tab 3 -> enter cause memo and handoff
            dlg.get_by_role("tab", name="交接任务包").click()
            pg.wait_for_timeout(200)
            memo = "已核对 11 月生产批次，确认硅胶垫圈硬度偏差"
            dlg.locator("#cause-note-input").fill(memo)
            dlg.get_by_role("button", name="确认交给专家").click()
            pg.wait_for_timeout(1200)
            snaps = db.fetch_all("SELECT confirmed_cause_note FROM action_handoff_snapshots")
            runner.check(
                "抽屉交接：自动冻结基线快照与原因备注",
                len(snaps) == 1 and memo in str(snaps[0]["confirmed_cause_note"]),
            )

            # 2) ActionsPage: Master-detail + plain business labels + null empty weeks
            pg.get_by_role("navigation", name="主导航").get_by_role("button", name="效果回看").click()
            pg.wait_for_timeout(1500)
            act_text = pg.locator("main").inner_text()
            runner.check(
                "效果回看：去除统计黑话并展示主从专项归因与冻结原因备注",
                "DiD 双重差分" not in act_text
                and "ITS 中断时间序列" not in act_text
                and "扣除竞品波动（推荐）" in act_text
                and "改前冻结基线" in act_text
                and memo in act_text
                and "改前典型原话" in act_text
                and "改后最新原话" in act_text,
            )
            pg.locator("button.chart-toggle").first.click()
            pg.wait_for_timeout(200)
            table_text = pg.locator(".chart-frame table").first.inner_text()
            runner.check(
                "效果回看：空周按「无样本」如实留空不插值补齐",
                "无样本" in table_text,
            )

            # 3) Decoupled Query Lab
            pg.get_by_role("navigation", name="主导航").get_by_role("button", name="查数").click()
            pg.wait_for_timeout(1200)
            q_init = pg.locator("main").inner_text()
            runner.check(
                "查数页：解耦报告规划墙，专注原话与多维检索",
                "查数" in q_init and "立即查数" in q_init and "5 关规划卡" not in q_init,
            )
            pg.get_by_label("按站点筛选").select_option("DE")
            pg.get_by_label("按星级筛选").select_option("1")
            pg.get_by_role("button", name="立即查数").click()
            pg.wait_for_timeout(1200)
            q_res = pg.locator("main").inner_text()
            runner.check(
                "查数页：多维筛选（DE + 1 星）命中原话并支持 CSV 导出与直达报告",
                "DE 站" in q_res
                and "导出 CSV" in q_res
                and "报告素材" in q_res,
            )

            # 4) Reports Center: template workspace + 6-section TOC
            pg.locator("[data-testid=query-saved-snippets-counter]").click()
            pg.wait_for_timeout(1200)
            r_text = pg.locator("main").inner_text()
            runner.check(
                "报告中心：冷启动右侧工作台展开并展示试用首份免扣点数",
                "报告大纲结构" in r_text and "试用首份免扣点数" in r_text,
            )
            pg.get_by_role("button", name="确认规划并生成报告").click()
            pg.wait_for_timeout(2000)
            r_after = pg.locator("main").inner_text()
            toc_btns = pg.locator("nav[aria-label='报告六段目录'] button").count()
            runner.check(
                "报告中心：生成后自动打开正文并展示 6 段快捷目录",
                toc_btns == 6 and "1. 结论摘要" in r_after and "6. 口径与局限声明" in r_after,
                f"toc_btns={toc_btns}",
            )

            # 5) ProductDetail: 4 consolidated business tabs + filterable quote library
            pg.goto(f"{base_url}/#/products/prod_ws_01")
            pg.wait_for_timeout(1500)
            ptabs = pg.locator("[role='tablist'] [role='tab']").all_inner_texts()
            runner.check(
                "单品详情：合并为 4 个高密度业务页签",
                ptabs == ["健康与问题诊断", "卖点与竞品对比", "原话明细库", "口碑与履约"],
                ptabs,
            )
            pg.get_by_role("tab", name="原话明细库").click()
            pg.wait_for_timeout(400)
            pg.get_by_label("按情感筛选单品原话").select_option("negative")
            pg.wait_for_timeout(200)
            runner.check(
                "单品原话明细库：支持多维筛选与逐条人工纠错",
                pg.locator(".quote-card").count() >= 1 and "人工纠正标签" in pg.locator("main").inner_text(),
            )

            # 6) ConnectorsPage: Data coverage & capability unlock panel
            pg.get_by_role("button", name="数据源与设置").click()
            pg.wait_for_timeout(1200)
            c_text = pg.locator("main").inner_text()
            runner.check(
                "数据源与设置：顶部展示统一数据覆盖进度条与 4 个页签",
                "数据覆盖" in c_text
                and "公开评论" in c_text
                and "订单与退货" in c_text
                and "客服工单" in c_text
                and "广告搜索词" in c_text
                and "上传 CSV" in c_text,
            )

            browser.close()

    runner.check("Batch 2 全程无脚本错误", not errs, errs)
    return runner.summary()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Batch 2 audit remediation browser E2E check.")
    parser.add_argument("--base", default=DEFAULT_BASE_URL)
    args = parser.parse_args()
    return run(args.base.rstrip("/"))


if __name__ == "__main__":
    sys.exit(main())
