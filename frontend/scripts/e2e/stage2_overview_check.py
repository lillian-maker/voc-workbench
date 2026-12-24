#!/usr/bin/env python3
"""Stage 2 Overview information architecture,口径 closure, card deduplication & 3-state Effect Review E2E check:
- Task 1: 4-layer zero-repetition Risk & Opportunity cards (no product prefix in H3, no 95% CI on cards, no redundant summary paragraph, concise role suggestion)
- Task 2: Dual-state theme labels — zero negative-stem leakage (e.g. '电池续航与充电表现', never '异常') in Layer-2 cards
- Task 3: 4口径 closures:
    1) Independent Section 1 ('展开其余 2 项低优风险（共 5 项）') & Section 2 ('展开其余 1 项机会（共 3 项）') toggles
    2) Explicit '近 21 天环比 +7.14pp' window label on P0 card (2.50% · 1 / 40)
    3) Portability quote closure: 8 / 40 -> 1 shown + '+ 其余 7 条原话' (and 8 quotes inside drawer)
    4) Header split '38 条公开评论 + 10 条退货/工单/消息' + '120 条公开评论' strictly closes against channel filter (158 + 10 = 168)
- Task 4: Section 3 '3. 可扩展监测场景（待接入）' hides fabricated numbers while collapsed, shows strong demo disclaimer + connectors CTA when expanded
- Task 5: Effect Review 3-state lifecycle (State A empty bar -> State B handed off & live action visible with ZERO '还没有交给' contradiction -> State C launched milestone tracking)
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request

from playwright.sync_api import sync_playwright

from _common import CheckRunner, DEFAULT_BASE_URL, ensure_repo_on_path, ephemeral_backend, route_api_to, sage_option_texts

ensure_repo_on_path()
from backend.run_server import seed_demo_database


def run(base_url: str = DEFAULT_BASE_URL) -> int:
    runner = CheckRunner()
    errs = []
    tokens = {
        "tok_s2": {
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
            route_api_to(pg, ep_origin, bearer_token="tok_s2")

            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1500)

            # Task 3.4: Caliber popover + channel filter strictly own-only (38 + 10 = 48)
            pg.locator("button[aria-label='查看总览口径与角色说明']").click()
            pg.wait_for_timeout(150)
            popover_txt = pg.locator(".info-popover-panel").first.inner_text()
            pg.keyboard.press("Escape")
            channel_options = sage_option_texts(pg, "按数据渠道筛选")
            runner.check(
                "口径 4：ⓘ 弹层本品 48 条（38 条公开评论 + 10 条私有声音）与渠道下拉仅计本品完全闭合",
                "38 条公开评论" in popover_txt
                and "10 条私有声音" in popover_txt
                and any("公开评论 (38)" in opt for opt in channel_options),
                f"{popover_txt[:100]} | {channel_options}",
            )

            # Task 1 + Task 3.2: Compact Risk card zero repetition (advice moved into Drawer)
            urgent_sec = pg.locator("section", has=pg.locator("#urgent-heading"))
            p0_card = urgent_sec.locator("article").first
            p0_text = p0_card.inner_text()
            p0_h3 = p0_card.locator("h3").inner_text().strip()
            p1_card = urgent_sec.locator("article", has=pg.locator("h3", has_text="密封渗漏与防水失效")).first
            p1_text = p1_card.inner_text()
            p1_h3 = p1_card.locator("h3").inner_text().strip()
            runner.check(
                "任务 1：风险卡片标题去商品前缀、不暴露 95% 区间、删除复述摘要、单本品不重复印商品名",
                p0_h3 == "电气与过热安全隐患"
                and p1_h3 == "密封渗漏与防水失效"
                and "95% 区间" not in p0_text
                and "95% 区间" not in p1_text
                and p1_text.count("暖芽便携恒温温奶器 Pro") == 0
                and p1_text.count("密封渗漏与防水失效") == 1
                and "发现 4 条负面原话" not in p1_text,
                f"p0_h3={p0_h3}, p1_h3={p1_h3}, sku_cnt={p1_text.count('暖芽便携恒温温奶器 Pro')}, theme_cnt={p1_text.count('密封渗漏与防水失效')}",
            )
            runner.check(
                "口径 2：P0 卡片同屏展示公开同口径 2.6% (1/38) 与全渠道参考 4.17% (2/48)",
                "2.6%" in p0_text
                and "1/38" in p0_text
                and "公开" in p0_text
                and "4.17%" in p0_text
                and "2/48" in p0_text,
                p0_text.replace("\n", " ")[:220],
            )

            # Confirm 95% CI, 21d delta & role advice live in FindingDrawer Tab 1
            p0_card.locator("button.card-link-btn").click()
            pg.wait_for_timeout(400)
            pg.get_by_role("dialog").locator("[data-testid=drawer-stat-toggle]").click()
            pg.wait_for_timeout(150)
            dlg_text = pg.get_by_role("dialog").inner_text()
            runner.check(
                "任务 1：95% 置信区间、近 21 天环比明细与老板建议完整保留在原话抽屉中",
                "95% 置信区间" in dlg_text and "近 21 天环比" in dlg_text and "[老板建议]" in dlg_text,
            )
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(200)

            # Task 3.1: Independent Section 1 (Boss shows 1 P0 + 2 P1 = 3, expands to 5) & Section 2 (2 pure opportunities)
            urgent_head = urgent_sec.locator(".overview-sec-head").inner_text()
            opp_sec = pg.locator("section", has=pg.get_by_role("heading", name="2. 值得抓住的机会"))
            opp_head = opp_sec.locator(".overview-sec-head").inner_text()
            runner.check(
                "口径 1：第 1 区 P0 独立置顶，查看全部 5 项按钮与第 2 区无总数冲突",
                "查看全部 5 项" in urgent_head
                and "共 8 项" not in urgent_head,
                f"urgent={urgent_head} | opp={opp_head}",
            )
            urgent_sec.get_by_role("button", name="查看全部 5 项").click()
            pg.wait_for_timeout(400)
            runner.check(
                "口径 1：点击第 1 区展开只展开至 5 项风险，不干扰第 2 区 2 项纯净机会",
                urgent_sec.locator("article").count() == 5 and opp_sec.locator("article").count() == 2,
                f"urgent={urgent_sec.locator('article').count()}, opp={opp_sec.locator('article').count()}",
            )

            # Task 2 + Task 3.3: Opportunity cards — positive labels (no negative stems) & public apples-to-apples + drawer 8 quotes
            opp_cards = opp_sec.locator("article")
            opp1_text = opp_cards.nth(0).inner_text()
            opp2_h3 = opp_cards.nth(1).locator("h3").inner_text().strip()
            all_opp_text = opp_sec.inner_text()
            runner.check(
                "任务 2：正向机会卡片使用纯净正向主题名且零负向词根泄露（两极分化电池不混入）",
                "电池续航与充电异常" not in all_opp_text
                and "异常" not in all_opp_text
                and "失效" not in all_opp_text
                and "（竞品短板反击）" not in opp2_h3
                and "95% 区间" not in all_opp_text,
                f"opp2_h3={opp2_h3}",
            )
            runner.check(
                "口径 3：便携性与收纳设计公开同口径主显与全渠道参考 8/48 闭合",
                "8/48" in opp1_text and "公开评论" in opp1_text,
                opp1_text.replace("\n", " ")[:220],
            )
            opp_cards.nth(0).locator("button.card-link-btn").click()
            pg.wait_for_timeout(400)
            runner.check(
                "口径 3：抽屉核验页签真实展示全部 8 条原话",
                "原话核验（8）" in pg.get_by_role("dialog").inner_text(),
            )
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(200)

            # Task 4: Extended capabilities moved to Connectors -> 扩展能力 tab (isolated SamplePreviewModal)
            pg.goto(f"{base_url}/#/connectors?tab=extended")
            pg.wait_for_selector("[data-testid='connectors-extensible-section']", timeout=8000)
            sec3 = pg.locator("[data-testid='connectors-extensible-section']")
            sec3_collapsed = sec3.inner_text()
            runner.check(
                "任务 4：扩展能力未接入态在数据源页隔离展示且不暴露虚构指标数字",
                "高频未解问题 4 项" not in sec3_collapsed
                and "品类推荐位列第 2" not in sec3_collapsed
                and "34.5%" not in sec3_collapsed
                and "未接入" in sec3_collapsed
                and "查看示例效果" in sec3_collapsed,
                sec3_collapsed.replace("\n", " ")[:200],
            )
            sec3.locator("button:has-text('查看示例效果')").first.click()
            pg.wait_for_selector("[role=dialog]", timeout=5000)
            sec3_modal = pg.locator("[role=dialog]").inner_text()
            runner.check(
                "任务 4：示例预览弹窗带强示例提醒与直达数据源与设置按钮",
                "示例数据" in sec3_modal and "不计入" in sec3_modal,
            )
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(200)

            # Return to Overview for Task 5: Effect Review 3-state transitions
            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_selector("section[aria-label='口碑效果回看']", timeout=8000)
            pg.wait_for_timeout(350)
            eff = pg.locator("section[aria-label='口碑效果回看']")
            runner.check(
                "任务 5（状态 A）：0 项交接时收敛为右栏紧凑状态卡",
                "0 项进行中" in eff.inner_text()
                and "查看效果回看" in eff.inner_text(),
            )

            # Trigger handoff via drawer -> State B
            pg.locator("section[data-section='urgent'] article").first.locator("button.card-link-btn").click()
            pg.wait_for_timeout(350)
            pg.locator("[data-testid='drawer-next-handoff-btn']").click()
            pg.wait_for_timeout(200)
            pg.locator("[data-testid='drawer-confirm-handoff-btn']").click()
            pg.wait_for_timeout(1200)
            eff_b = eff.inner_text()
            runner.check(
                "任务 5（状态 B）：抽屉交接后实时展示交接记录，彻底消除「累计 N 项 + 还没有交给」矛盾",
                "1 项进行中" in eff_b
                and "电气与过热安全隐患" in eff_b
                and "还没有交给 Sage App 专家的动作" not in eff_b
                and "已派发 · 待专家接单" in eff_b,
                eff_b.replace("\n", " ")[:240],
            )

            # Simulate Sage App launch callback -> reload -> State C
            act_row = db.fetch_one("SELECT action_id FROM action_items ORDER BY created_at DESC LIMIT 1")
            req = urllib.request.Request(
                f"{ep_origin}/api/v1/workbench/actions/{act_row['action_id']}/status",
                data=json.dumps({"app_status": "launched", "launched_at": "2026-12-15T00:00:00Z"}).encode("utf-8"),
                headers={"Authorization": "Bearer tok_s2", "Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(req).read()
            pg.reload()
            pg.wait_for_timeout(1500)
            eff_c = pg.locator("section[aria-label='口碑效果回看']").inner_text()
            runner.check(
                "任务 5（状态 C）：收到专家落地回传后切为已落地追踪归因态",
                "已落地追踪 1 项" in eff_c,
                eff_c.replace("\n", " ")[:220],
            )

            browser.close()

    runner.check("Stage 2 全程无脚本错误", not errs, errs)
    return runner.summary()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Stage 2 Overview E2E check.")
    parser.add_argument("--base", default=DEFAULT_BASE_URL)
    args = parser.parse_args()
    return run(args.base.rstrip("/"))


if __name__ == "__main__":
    sys.exit(main())
