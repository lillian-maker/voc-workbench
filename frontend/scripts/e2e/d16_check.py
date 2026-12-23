#!/usr/bin/env python3
"""D16 browser verification: live overview findings across ready, insufficient-sample, and not-connected states."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request

from playwright.sync_api import sync_playwright

from _common import CheckRunner, DEFAULT_API_URL, DEFAULT_BASE_URL, ensure_repo_on_path, ephemeral_backend, route_api_to

ensure_repo_on_path()
from backend.run_server import seed_demo_database


def _setup_d16_tenants(db) -> None:
    seed_demo_database(db)
    with db.transaction() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO tenants(tenant_id, workspace_id, name, subscription_tier) "
            "VALUES ('tenant_sm','ws_sm','小样本店铺','starter')"
        )
        conn.execute(
            "INSERT OR IGNORE INTO tenants(tenant_id, workspace_id, name, subscription_tier) "
            "VALUES ('tenant_empty_d16','ws_empty_d16','未接入新店','starter')"
        )
        conn.execute(
            """INSERT OR IGNORE INTO monitored_products(
                product_id, tenant_id, workspace_id, slot_index, is_own_product,
                platform, site, country_code, external_sku_or_asin, title, category
            ) VALUES ('prod_sm_99','tenant_sm','ws_sm',0,1,'amazon','amazon.com','US','B0SM000099','极简温奶杯','母婴')"""
        )
        rows = [
            ("v_sm_01", "THM-PQ-08", "negative", "en", "Smoke came from the charging base.", "充电底座冒烟。", 1),
            ("v_sm_02", "THM-PQ-09", "negative", "de", "Material fühlt sich sehr dünn an.", "材质感觉非常单薄。", 2),
            ("v_sm_03", "THM-PQ-09", "negative", "ja", "プラスチックが安っぽいです。", "塑料感比较廉价。", 2),
            ("v_sm_04", "THM-UD-08", "positive", "en", "Very compact for short trips.", "短途出行非常小巧便携。", 5),
        ]
        for vid, tid, sent, lang, raw, zh, rating in rows:
            conn.execute(
                """INSERT INTO voices(
                    voice_id, tenant_id, workspace_id, product_id, source_domain,
                    platform, site, country_code, source_lang, locale, occurred_at,
                    rating, is_own_product, is_vine, content_redacted, translated_zh,
                    translated_en, pii_redacted_at, pii_findings_count, dedup_hash
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    vid, "tenant_sm", "ws_sm", "prod_sm_99", "review",
                    "amazon", "amazon.com", "US", lang, f"{lang}-US", "2026-12-10T09:00:00Z",
                    rating, 1, 0, raw, zh, raw, "2026-12-10T09:01:00Z", 0, f"hash_{vid}",
                ),
            )
            conn.execute(
                """INSERT INTO label_results(
                    label_id, tenant_id, workspace_id, voice_id, theme_id,
                    sentiment, intensity, intent, persona, confidence,
                    label_method, is_countable, model_version, api_route
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    f"lbl_{vid}", "tenant_sm", "ws_sm", vid, tid,
                    sent, 4, "defect" if sent == "negative" else "praise", "parent", 0.9,
                    "model", 1, "v7.5.1", "API1",
                ),
            )


def run(base_url: str = DEFAULT_BASE_URL, api_url: str = DEFAULT_API_URL) -> int:
    _ = api_url
    runner = CheckRunner()
    tokens = {
        "tok_ready": {"tenant_id": "tenant_ws", "workspace_id": "ws_main", "user_id": "user_owner", "role": "admin"},
        "tok_sm": {"tenant_id": "tenant_sm", "workspace_id": "ws_sm", "user_id": "u_sm", "role": "admin"},
        "tok_new": {"tenant_id": "tenant_empty_d16", "workspace_id": "ws_empty_d16", "user_id": "u_new", "role": "admin"},
    }
    errs = []

    with ephemeral_backend(tokens=tokens, setup_db=_setup_d16_tenants) as (ep_origin, _, _):
        req = urllib.request.Request(
            f"{ep_origin}/api/v1/workbench/overview",
            headers={"Authorization": "Bearer tok_ready"},
        )
        ov = json.load(urllib.request.urlopen(req))
        findings = ov["findings"]
        urgent_api = [f for f in findings if f["layer"] == "urgent"]
        opp_api = [f for f in findings if f["layer"] == "opportunity"]

        with sync_playwright() as p:
            browser = p.chromium.launch()

            # 1) 已就绪状态 (isolated seeded WarmSprout tenant)
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            pg.on("pageerror", lambda e: errs.append(str(e)))
            route_api_to(pg, ep_origin, bearer_token="tok_ready")
            handoff_bodies = []
            pg.on(
                "request",
                lambda r: handoff_bodies.append(json.loads(r.post_data or "{}"))
                if r.url.endswith("/api/v1/workbench/actions/handoff")
                else None,
            )
            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1600)
            main_text = pg.locator("main").inner_text()
            runner.check(
                "已就绪：显示后端真实主题且不含旧示例数字",
                urgent_api[0]["theme_name"] in main_text
                and opp_api[0]["theme_name"] in main_text
                and "1218" not in main_text
                and "889" not in main_text
                and "星护宝" not in main_text,
            )
            runner.check(
                "已就绪：卡片含比例、分子分母、原话与专家",
                (f"{urgent_api[1]['rate_pct']:.1f}%" in main_text or f"{urgent_api[1]['rate_pct']:.2f}%" in main_text)
                and (f"{urgent_api[1]['numerator']}/{urgent_api[1]['denominator']}" in main_text or f"{urgent_api[1]['numerator']} / {urgent_api[1]['denominator']}" in main_text)
                and urgent_api[1]["quotes"][0]["zh"][:10] in main_text
                and f"推荐交给：{urgent_api[0]['handoff_target'][:8]}" in main_text,
            )

            # Role switching keeps safety card pinned first and reorders non-safety cards
            def urgent_titles():
                sec = pg.locator("section", has=pg.locator("#urgent-heading"))
                return sec.locator("article h3").all_inner_texts()

            boss_order = urgent_titles()
            pg.get_by_role("group", name="角色视角切换").get_by_role("button", name="产品").click()
            pg.wait_for_timeout(200)
            prod_order = urgent_titles()
            pg.get_by_role("group", name="角色视角切换").get_by_role("button", name="客服").click()
            pg.wait_for_timeout(200)
            cs_order = urgent_titles()
            runner.check(
                "已就绪：切换角色时安全卡片永远置顶且保底展示常规重点",
                len(boss_order) >= 3
                and len(prod_order) >= 3
                and len(cs_order) >= 3
                and urgent_api[0]["theme_name"] in boss_order[0]
                and urgent_api[0]["theme_name"] in prod_order[0]
                and urgent_api[0]["theme_name"] in cs_order[0],
                f"boss={boss_order[0]} prod={prod_order[0]} cs={cs_order[0]}",
            )
            runner.check(
                "已就绪：角色切换会重排非安全卡片顺序",
                boss_order != prod_order and boss_order != cs_order,
                f"boss={boss_order} vs prod={prod_order} vs cs={cs_order}",
            )

            # Drawer opens real quotes and hands off with card's own product_id
            pg.locator("button.card-link-btn").first.click()
            pg.wait_for_timeout(400)
            dlg_text = pg.get_by_role("dialog").inner_text()
            runner.check(
                "已就绪：抽屉显示真实脱敏原话与中文对照",
                urgent_api[0]["quotes"][0]["original"] in dlg_text
                and urgent_api[0]["quotes"][0]["zh"] in dlg_text,
            )
            pg.locator("[data-testid='drawer-next-handoff-btn']").click()
            pg.wait_for_timeout(200)
            pg.locator("[data-testid='drawer-confirm-handoff-btn']").click()
            pg.wait_for_timeout(1000)
            runner.check(
                "已就绪：交接请求携带卡片自身 product_id 与 theme_id",
                bool(handoff_bodies)
                and handoff_bodies[-1].get("product_id") == urgent_api[0]["product_id"]
                and handoff_bodies[-1].get("theme_id") == urgent_api[0]["theme_id"],
                handoff_bodies[-1] if handoff_bodies else "none",
            )
            pg.close()

            # 2) 样本不足状态 (tok_sm, 4 voices on prod_sm_99, including D20 safety keyword "Smoke")
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            pg.on("pageerror", lambda e: errs.append(str(e)))
            sm_handoffs = []
            pg.on(
                "request",
                lambda r: sm_handoffs.append(json.loads(r.post_data or "{}"))
                if r.url.endswith("/api/v1/workbench/actions/handoff")
                else None,
            )
            route_api_to(pg, ep_origin, bearer_token="tok_sm")
            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1600)
            m = pg.locator("main").inner_text()
            first_card = pg.locator("section", has=pg.locator("#urgent-heading")).locator("article").first.inner_text()
            runner.check(
                "样本不足：显示样本不足且不出百分比，保留条数与原话",
                "小样本店铺 · 客户声音总览" in m
                and "样本不足" in first_card
                and "%" not in first_card
                and ("1/4" in first_card or "1 / 4" in first_card)
                and ("充电底座冒烟" in first_card or "Smoke came from the charging base." in first_card),
                first_card.replace("\n", " ")[:180],
            )
            runner.check("样本不足：D20 安全关键词置顶 P0", "P0 安全" in first_card or "安全置顶 · P0" in first_card)
            pg.locator("button.card-link-btn").first.click()
            pg.wait_for_timeout(400)
            pg.locator("[data-testid='drawer-next-handoff-btn']").click()
            pg.wait_for_timeout(200)
            pg.locator("[data-testid='drawer-confirm-handoff-btn']").click()
            pg.wait_for_timeout(1000)
            runner.check(
                "样本不足：多租户交接携带本工作区 prod_sm_99（非硬编码）",
                bool(sm_handoffs) and sm_handoffs[-1].get("product_id") == "prod_sm_99",
                sm_handoffs[-1] if sm_handoffs else "none",
            )
            pg.close()

            # 3) 未接入状态 (tok_new)
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            pg.on("pageerror", lambda e: errs.append(str(e)))
            route_api_to(pg, ep_origin, bearer_token="tok_new")
            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(1600)
            m = pg.locator("main").inner_text()
            runner.check(
                "未接入：显示引导且不展示真实或示例数字",
                "未接入新店 · 客户声音总览" in m
                and "还没有接入你的商品数据" in m
                and "1. 现在要你处理" not in m,
            )
            pg.close()
            browser.close()

    runner.check("D16 全程无脚本错误", not errs, errs)
    return runner.summary()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run D16 overview live findings E2E check.")
    parser.add_argument("--base", default=DEFAULT_BASE_URL)
    parser.add_argument("--api", default=DEFAULT_API_URL)
    args = parser.parse_args()
    return run(args.base.rstrip("/"), args.api.rstrip("/"))


if __name__ == "__main__":
    sys.exit(main())
