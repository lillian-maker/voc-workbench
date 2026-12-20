#!/usr/bin/env python3
"""Stage 6 Overview Polish & CS Micro-Loop E2E verification.

Verifies Stage 6 Tasks 1-4:
  - Task 1: Aggregated `全部私有渠道 (10)` option in channel dropdown; CS KPI 2 clicks
    directly into `private_all`; CS role summary's stale warning button triggers sync and
    auto-hides on completion.
  - Task 2: CS perspective cards strip competitor noise (`优于竞品` / `与竞品中位持平` /
    `竞品同口径中位`) and display real `渠道构成` + `1★ 占比` + prioritize private-channel
    quotes; single own-product workspaces omit per-card SKU repetition; site + language badges
    merge cleanly into a single badge (`US · 英语` / `DE / US · 德/英`) keeping <= 4 badges/card.
  - Task 3: CS KPI 3 (`多语种差评站点覆盖`) derives strictly from real negative findings
    (exposes `含折叠项中的 JP 站反馈`, clicks to auto-expand all 5 cards revealing JP; drops JP
    honestly when sliced to private_all or DE); same-date secondary sort deterministically places
    `核心功能失效与故障 (5/40)` before `密封渗漏与防水失效 (4/40)` and declares the rule.
  - Task 4: All 5 roles consistency (zero `95% 稳定区间`, `95% 置信区间` only in Product,
    Brand promoted opportunities with P0 pin, Boss Chinese-only quotes, clean filter reset).
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import CheckRunner, DEFAULT_BASE_URL, ensure_repo_on_path, ephemeral_backend, route_api_to

ensure_repo_on_path()
from backend.run_server import seed_demo_database


def run(base_url: str = DEFAULT_BASE_URL) -> int:
    runner = CheckRunner()
    console_errors = []
    page_errors = []
    tokens = {
        "tok_s6": {
            "tenant_id": "tenant_ws",
            "workspace_id": "ws_main",
            "user_id": "user_owner",
            "role": "admin",
        }
    }

    with ephemeral_backend(tokens=tokens, setup_db=seed_demo_database) as (ep_origin, _, _):
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            pg.on("pageerror", lambda e: page_errors.append(str(e)))
            pg.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            route_api_to(pg, ep_origin, bearer_token="tok_s6")

            try:
                pg.goto(f"{base_url}/#/workbench")
                pg.wait_for_selector("section[data-section='urgent'] article", timeout=10000)
                pg.wait_for_timeout(450)

                role_group = pg.get_by_role("group", name="角色视角切换")

                # ----------------------------------------------------------------
                # Task 1.1: Aggregated `全部私有渠道 (10)` option position & lag
                # ----------------------------------------------------------------
                ch_select = pg.get_by_label("按数据渠道筛选")
                ch_options = [o.inner_text().strip() for o in ch_select.locator("option").all()]
                idx_review = next((i for i, o in enumerate(ch_options) if o.startswith("公开评论")), -1)
                idx_priv_all = next((i for i, o in enumerate(ch_options) if o.startswith("全部私有渠道 (10)")), -1)
                idx_return = next((i for i, o in enumerate(ch_options) if o.startswith("退货原因")), -1)
                runner.check(
                    "任务 1.1：渠道筛选新增「全部私有渠道 (10)」紧跟公开评论并位于细分私有渠道之上且带滞后标记",
                    idx_review == 1
                    and idx_priv_all == 2
                    and idx_return > idx_priv_all
                    and "天前" in ch_options[idx_priv_all],
                    f"options={ch_options}",
                )

                # ----------------------------------------------------------------
                # Task 2.2: Single-product SKU dedup + merged Site/Lang badge (Boss)
                # ----------------------------------------------------------------
                boss_cards = pg.locator("article.finding-card-compact")
                boss_p1 = pg.locator("section[data-section='urgent'] article").nth(1)
                boss_p1_text = boss_p1.inner_text()
                boss_p1_badges = [b.inner_text().strip() for b in boss_p1.locator(".badge").all()]
                boss_max_badges = max(
                    boss_cards.nth(i).locator(".badge").count() for i in range(boss_cards.count())
                )
                boss_all_text = pg.locator("main").inner_text()
                runner.check(
                    "任务 2.2（单本品去重 + 站点语种合并）：卡片不重复印商品名，站点语种合并为单标签且每卡 <= 4 枚徽章",
                    "暖芽便携恒温温奶器 Pro · B0WS000001" not in boss_p1_text
                    and "覆盖：" not in boss_all_text
                    and "站点：" not in boss_all_text
                    and "US · 英语" in boss_p1_badges
                    and boss_max_badges <= 4,
                    f"p1_badges={boss_p1_badges} | max_badges={boss_max_badges}",
                )

                # ----------------------------------------------------------------
                # Switch to CS Role for Tasks 1.2, 1.3, 2.1, 3.1, 3.2
                # ----------------------------------------------------------------
                role_group.get_by_role("button", name="客服").click()
                pg.wait_for_timeout(300)

                # Task 3.2: Deterministic same-date secondary sort + explicit subtitle rule
                cs_sec1_head = pg.locator("section[data-section='urgent'] .section-heading").inner_text()
                cs_urg_cards = pg.locator("section[data-section='urgent'] article")
                cs_urg_titles = [el.inner_text().strip() for el in cs_urg_cards.locator("h3").all()]
                runner.check(
                    "任务 3.2：客服视角同日（2026-12-10）按负面条数降序（7/48 排在 5/48 前）并声明排序规则",
                    cs_urg_titles[:3] == ["电气与过热安全隐患", "核心功能失效与故障", "密封渗漏与防水失效"]
                    and len(cs_urg_titles) == 4
                    and "按最新日期倒序，同日按负面条数降序" in cs_sec1_head,
                    f"titles={cs_urg_titles} | head={cs_sec1_head.replace(chr(10), ' ')}",
                )

                # Task 2.1: CS cards remove competitor noise & show channel composition + 1★ share + private quote first
                cs_card_texts = [cs_urg_cards.nth(i).inner_text() for i in range(cs_urg_cards.count())]
                cs_joined = "\n".join(cs_card_texts)
                cs_max_badges = max(
                    cs_urg_cards.nth(i).locator(".badge").count() for i in range(cs_urg_cards.count())
                )
                cs_card1_badges = [b.inner_text().strip() for b in cs_urg_cards.nth(1).locator(".badge").all()]
                runner.check(
                    "任务 2.1：客服卡片清除竞品对比噪音，改为真实「渠道构成 + 1★ 占比」并优先展示私有渠道原话",
                    "优于竞品" not in cs_joined
                    and "差于竞品" not in cs_joined
                    and "与竞品中位持平" not in cs_joined
                    and "竞品同口径中位" not in cs_joined
                    and "渠道构成：公开评论 4 · 退货原因 2 · 客服工单 1" in cs_card_texts[1]
                    and "代表原话（" in cs_card_texts[1]
                    and "DE / US · 德/英" in cs_card1_badges
                    and "渠道构成：公开评论 3 · 买家消息 1 · 退货原因 1" in cs_card_texts[2]
                    and "代表原话（" in cs_card_texts[2]
                    and cs_max_badges <= 4,
                    f"max_badges={cs_max_badges} | c1_badges={cs_card1_badges}",
                )

                # Task 3.1 (part A): CS KPI 3 truthfulness — JP is inside folded items, clicking KPI 3 auto-expands all 5
                cs_kpi3 = pg.locator("[data-testid=cs-kpi-multilingual-sites]")
                cs_kpi3_before = cs_kpi3.inner_text()
                cs_kpi3.click()
                pg.wait_for_timeout(300)
                cs_urg_expanded_count = pg.locator("section[data-section='urgent'] article").count()
                cs_expanded_text = pg.locator("section[data-section='urgent']").inner_text()
                cs_kpi3_after = cs_kpi3.inner_text()
                runner.check(
                    "任务 3.1（JP 真实性与点击展开）：默认标明「含折叠项中的 JP 站反馈」，点击 KPI 3 自动展开 5 项露出 JP 站",
                    "US / DE / JP" in cs_kpi3_before
                    and "含折叠项中的 JP 站反馈" in cs_kpi3_before
                    and cs_urg_expanded_count == 5
                    and "JP · 日语" in cs_expanded_text
                    and "含折叠项中的" not in cs_kpi3_after,
                    f"before={cs_kpi3_before.replace(chr(10), ' ')} | count={cs_urg_expanded_count}",
                )

                # Task 1.2 + Task 3.1 (part B): Click CS KPI 2 -> switches channel to private_all (10 voices, 2 findings, JP honestly omitted!)
                cs_kpi2 = pg.locator("[data-testid=cs-kpi-private-channels]")
                cs_kpi2_text_before = cs_kpi2.inner_text()
                cs_kpi2.click()
                pg.wait_for_timeout(550)
                selected_ch_val = ch_select.input_value()
                hit_summary = pg.locator("[data-testid=slice-hit-summary]").inner_text()
                stale_ctx = pg.locator("[data-testid=stale-channel-context]").inner_text()
                priv_cards_text = pg.locator("section[data-section='urgent']").inner_text()
                cs_kpi3_private = cs_kpi3.inner_text()
                runner.check(
                    "任务 1.2 + 3.1（KPI 2 一键私有渠道 + 零虚标）：切到「全部私有渠道 (10)」，仅展示真实有负面的 US / DE 并标注 JP 站当前无负面",
                    "点击一键筛选全部私有渠道" in cs_kpi2_text_before
                    and selected_ch_val == "private_all"
                    and "10 条样本" in hit_summary
                    and "全部私有渠道" in stale_ctx
                    and ("样本不足" in priv_cards_text or "条可计数样本" in priv_cards_text)
                    and "US / DE" in cs_kpi3_private
                    and "US / DE / JP" not in cs_kpi3_private
                    and "JP 站当前无负面" in cs_kpi3_private,
                    f"val={selected_ch_val} | hit={hit_summary} | kpi3={cs_kpi3_private.replace(chr(10), ' ')}",
                )

                # Reset filter cleanly back to 全部渠道
                pg.get_by_role("button", name="重置筛选").click()
                pg.wait_for_timeout(500)
                runner.check(
                    "任务 4（筛选重置无残留）：重置后恢复全部渠道且无残留筛选徽章",
                    ch_select.input_value() == ""
                    and pg.locator("[data-testid=slice-hit-summary]").count() == 0,
                )

                # Task 1.3: Click CS role summary's stale sync button -> triggers sync & auto-hides
                cs_sync_btn = pg.locator("[data-testid=cs-role-sync-btn]")
                sync_visible_before = cs_sync_btn.is_visible()
                cs_sync_btn.click()
                pg.wait_for_selector("[data-testid=freshness-synced-bar]", timeout=8000)
                pg.wait_for_timeout(550)
                sync_visible_after = cs_sync_btn.count() == 0
                ch_options_after = [o.inner_text().strip() for o in ch_select.locator("option").all()]
                kpi2_after_sync = cs_kpi2.inner_text()
                runner.check(
                    "任务 1.3：点击客服摘要「工单已滞后，建议先同步」后触发同步，滞后按钮自动消失且全渠道标签刷新为最新",
                    sync_visible_before
                    and sync_visible_after
                    and "全渠道已同步最新" in kpi2_after_sync
                    and all("天前" not in o for o in ch_options_after),
                    f"before={sync_visible_before} after_hidden={sync_visible_after} options={ch_options_after}",
                )

                # ----------------------------------------------------------------
                # Task 4: All 5 roles consistency sweep
                # ----------------------------------------------------------------
                ci_only_in_product = True
                no_old_ci_term = True
                brand_order_ok = False
                boss_zh_only_ok = False
                non_cs_keep_comp = True
                for r in ["老板", "产品", "品牌", "运营", "客服"]:
                    role_group.get_by_role("button", name=r).click()
                    pg.wait_for_timeout(250)
                    body_text = pg.locator("main").inner_text()
                    if "95% 稳定区间" in body_text:
                        no_old_ci_term = False
                    if r == "产品":
                        if "95% 置信区间" not in body_text:
                            ci_only_in_product = False
                    else:
                        if "95% 置信区间" in body_text:
                            ci_only_in_product = False
                    if r in ("老板", "产品", "品牌", "运营"):
                        if "竞品" not in body_text:
                            non_cs_keep_comp = False
                    if r == "品牌":
                        sec_order = [
                            el.get_attribute("data-section")
                            for el in pg.locator("section[data-section]").all()
                        ]
                        opp_cards = pg.locator("section[data-section='opportunity'] article").count()
                        brand_order_ok = sec_order == ["p0-pin", "opportunity", "urgent"] and opp_cards == 2
                    if r == "老板":
                        p0_text = pg.locator("section[data-section='urgent'] article").first.inner_text()
                        boss_zh_only_ok = (
                            ("外语原文见抽屉" in p0_text or "抽屉核验" in p0_text)
                            and "Charged overnight" not in p0_text
                            and "整夜充电后" in p0_text
                        )

                runner.check(
                    "任务 4（全 5 角色一致性）：零「95% 稳定区间」、仅产品视角显式展示「95% 置信区间」、品牌置顶卖点、老板纯中文原话、非客服保留竞品对照",
                    no_old_ci_term
                    and ci_only_in_product
                    and brand_order_ok
                    and boss_zh_only_ok
                    and non_cs_keep_comp,
                    f"no_old={no_old_ci_term} ci_prod={ci_only_in_product} brand={brand_order_ok} boss_zh={boss_zh_only_ok} comp={non_cs_keep_comp}",
                )

                runner.check(
                    "运行时零报错：控制台错误 = 0，页面异常 = 0",
                    len(console_errors) == 0 and len(page_errors) == 0,
                    f"console={console_errors} page={page_errors}",
                )
            finally:
                browser.close()

    return runner.summary()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=os.environ.get("VOC_E2E_BASE", DEFAULT_BASE_URL))
    args = parser.parse_args()
    sys.exit(run(args.base))
