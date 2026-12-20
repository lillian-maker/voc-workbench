#!/usr/bin/env python3
"""Stage A + B extended capabilities & data-lineage mode E2E verification (WarmSprout synthetic fixtures)."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from playwright.sync_api import sync_playwright

from _common import CheckRunner, DEFAULT_BASE_URL, DEV_TOKEN, ensure_repo_on_path, route_api_to


@contextmanager
def _extended_warmsprout_backend() -> Iterator[str]:
    ensure_repo_on_path()
    from backend.api.server import VocApiRouter, create_http_server
    from backend.core.db import Database
    from backend.run_server import seed_demo_database

    with tempfile.TemporaryDirectory(prefix="voc_stage_ab_") as tmpdir:
        db = Database(str(Path(tmpdir) / "stage_ab.sqlite3"))
        seed_demo_database(db)

        with db.transaction() as conn:
            # 1) Pre-purchase Q&A ticket (100% empirical)
            conn.execute(
                """INSERT INTO voices(
                    voice_id, tenant_id, workspace_id, product_id, source_domain, platform,
                    site, country_code, source_lang, locale, occurred_at, rating, is_own_product,
                    is_vine, journey_node, content_redacted, translated_zh, pii_redacted_at, dedup_hash
                ) VALUES (
                    'v_ext_qa_1', 'tenant_ws', 'ws_main', 'prod_ws_01', 'service_ticket', 'zendesk',
                    'zendesk.com', 'US', 'en', 'en-US', '2026-12-11T10:00:00Z', NULL, 1,
                    0, 'pre_purchase_qa',
                    'Does this portable warmer fit wide-neck glass bottles before I buy?',
                    '购买前咨询：这款便携温奶器兼容宽口玻璃奶瓶吗？',
                    '2026-12-11T10:00:00Z', 'h_ext_qa_1'
                )"""
            )
            # 2) Fulfillment records (calibrated logistics)
            for idx in range(4):
                conn.execute(
                    """INSERT INTO voices(
                        voice_id, tenant_id, workspace_id, product_id, source_domain, platform,
                        site, country_code, source_lang, locale, occurred_at, rating, is_own_product,
                        is_vine, content_redacted, translated_zh, pii_redacted_at, dedup_hash
                    ) VALUES (?, 'tenant_ws', 'ws_main', 'prod_ws_01', 'fulfillment', 'shopify',
                        'shopify.com', ?, 'en', 'en-US', '2026-12-11T12:00:00Z', NULL, 1, 0, ?, ?,
                        '2026-12-11T12:00:00Z', ?)""",
                    (
                        f"v_ext_ful_{idx}",
                        "US" if idx < 3 else "DE",
                        f"[UPS · BCH_WS_2511A] Outer box crushed and silicone cap dented during transit #{idx}",
                        f"运输外箱压损，硅胶盖轻微凹陷 #{idx}",
                        f"h_ext_ful_{idx}",
                    ),
                )
            # 3) Parent seller_uploads + D14 Survey NPS, D23 Capabilities, D24 Cost, D27 Batches
            for code in ("D14", "D23", "D24", "D27"):
                conn.execute(
                    """INSERT INTO seller_uploads(
                        upload_id, tenant_id, workspace_id, dataset_code, filename_redacted,
                        accepted_rows, rejected_rows, uploaded_by
                    ) VALUES (?, 'tenant_ws', 'ws_main', ?, ?, 1, 0, 'user_owner')""",
                    (f"upl_ext_{code}", code, f"{code.lower()}_fixture.csv"),
                )
            for idx in range(10):
                seg = "promoter" if idx < 6 else ("passive" if idx < 8 else "detractor")
                conn.execute(
                    "INSERT INTO seller_table_rows(row_id, tenant_id, workspace_id, upload_id, dataset_code, sku, payload_json) "
                    "VALUES (?, 'tenant_ws', 'ws_main', 'upl_ext_D14', 'D14', 'B0WS000001', ?)",
                    (f"sr_d14_{idx}", json.dumps({"nps_segment": seg, "score": 9 if seg == "promoter" else 6})),
                )
            conn.execute(
                "INSERT INTO seller_table_rows(row_id, tenant_id, workspace_id, upload_id, dataset_code, sku, payload_json) "
                "VALUES ('sr_d23_1', 'tenant_ws', 'ws_main', 'upl_ext_D23', 'D23', 'B0WS000001', ?)",
                (json.dumps({"capability_tag": "leak_proof_seal", "spec_value": "双层防漏硅胶密封圈"}),),
            )
            conn.execute(
                "INSERT INTO seller_table_rows(row_id, tenant_id, workspace_id, upload_id, dataset_code, sku, payload_json) "
                "VALUES ('sr_d23_2', 'tenant_ws', 'ws_main', 'upl_ext_D23', 'D23', 'B0WS000001', ?)",
                (json.dumps({"capability_tag": "compact_travel_fit", "spec_value": "便携小巧车载收纳"}),),
            )
            conn.execute(
                "INSERT INTO seller_table_rows(row_id, tenant_id, workspace_id, upload_id, dataset_code, sku, payload_json) "
                "VALUES ('sr_d24_1', 'tenant_ws', 'ws_main', 'upl_ext_D24', 'D24', 'B0WS000001', ?)",
                (
                    json.dumps(
                        {
                            "currency": "USD",
                            "unit_cost": 45.0,
                            "return_handling_cost": 12.5,
                            "warranty_cost": 55.0,
                            "effective_date": "2026-12-01",
                        }
                    ),
                ),
            )
            conn.execute(
                "INSERT INTO seller_table_rows(row_id, tenant_id, workspace_id, upload_id, dataset_code, sku, payload_json) "
                "VALUES ('sr_d27_1', 'tenant_ws', 'ws_main', 'upl_ext_D27', 'D27', 'B0WS000001', ?)",
                (
                    json.dumps(
                        {
                            "batch_id": "BCH_WS_2511A",
                            "production_date": "2025-11-05",
                            "factory_name": "Plant-SZ-A",
                            "quantity": 1200,
                            "defect_rate": 0.08,
                        }
                    ),
                ),
            )
            conn.execute(
                "INSERT INTO seller_table_rows(row_id, tenant_id, workspace_id, upload_id, dataset_code, sku, payload_json) "
                "VALUES ('sr_d27_2', 'tenant_ws', 'ws_main', 'upl_ext_D27', 'D27', 'B0WS000001', ?)",
                (
                    json.dumps(
                        {
                            "batch_id": "BCH_WS_2512B",
                            "production_date": "2025-12-01",
                            "factory_name": "Plant-SZ-B",
                            "quantity": 1500,
                            "defect_rate": 0.015,
                        }
                    ),
                ),
            )
            # 4) Parent oauth_connection + D13 Ad Search Terms
            conn.execute(
                """INSERT INTO oauth_connections(
                    connection_id, tenant_id, workspace_id, platform, shop_account_id,
                    kms_token_ref, status, last_refreshed_at
                ) VALUES (
                    'conn_ads_ext', 'tenant_ws', 'ws_main', 'amazon_ads', 'ads_profile_demo',
                    'kms_ads_demo', 'connected', '2026-12-11T08:00:00Z'
                )"""
            )
            conn.execute(
                """INSERT INTO ad_search_term_rows(
                    row_id, tenant_id, workspace_id, connection_id, profile_id, report_id,
                    ad_product, report_date, campaign_id, ad_group_id, keyword_id,
                    search_term_redacted, search_term_hash, impressions, clicks, cost,
                    purchases, sales, units_sold, currency
                ) VALUES
                    ('ad_ext_1', 'tenant_ws', 'ws_main', 'conn_ads_ext', 'prof1', 'rep1',
                     'SPONSORED_PRODUCTS', '2026-12-10', 'c1', 'ag1', 'k1',
                     'leak proof portable bottle warmer', 'h_ad_1', 4200, 120, 96.5, 2, 118.0, 2, 'USD'),
                    ('ad_ext_2', 'tenant_ws', 'ws_main', 'conn_ads_ext', 'prof1', 'rep1',
                     'SPONSORED_PRODUCTS', '2026-12-10', 'c1', 'ag1', 'k2',
                     'travel baby warmer cordless', 'h_ad_2', 3800, 95, 42.0, 18, 1062.0, 18, 'USD')"""
            )
            # 5) Parent ai_visibility_prompts + D34 AI Visibility Runs & Answers
            conn.execute(
                """INSERT INTO ai_visibility_prompts(
                    prompt_id, tenant_id, workspace_id, category, prompt_index, prompt_text
                ) VALUES ('P01', 'tenant_ws', 'ws_main', 'buying', 1, 'Best portable baby bottle warmer')"""
            )
            for plat in ("chatgpt", "perplexity"):
                for run_no in (1, 2, 3):
                    rid = f"air_{plat}_{run_no}"
                    conn.execute(
                        """INSERT INTO ai_visibility_runs(
                            run_id, tenant_id, workspace_id, product_id, prompt_id, platform, run_number, started_at, status
                        ) VALUES (?, 'tenant_ws', 'ws_main', 'prod_ws_01', 'P01', ?, ?, '2026-12-11T08:00:00Z', 'completed')""",
                        (rid, plat, run_no),
                    )
                    conn.execute(
                        """INSERT INTO ai_visibility_answers(
                            answer_id, tenant_id, workspace_id, run_id, raw_answer_redacted,
                            brand_mentioned, brand_cited
                        ) VALUES (?, 'tenant_ws', 'ws_main', ?, 'WarmSprout recommended for travel.', 1, 1)""",
                        (f"aia_{plat}_{run_no}", rid),
                    )

        lineage_manifest = {
            "datasets": [
                {"dataset_code": "D01", "source_category": "empirical_real", "rows": 168, "target_tables": ["voice_items (source_domain='review')"]},
                {"dataset_code": "FULFILLMENT", "source_category": "calibrated_derived", "rows": 4, "target_tables": ["voice_items (source_domain='fulfillment')"]},
                {"dataset_code": "D13", "source_category": "calibrated_derived", "rows": 2, "target_tables": ["ad_search_term_rows"]},
                {"dataset_code": "D14", "source_category": "calibrated_derived", "rows": 10, "target_tables": ["seller_table_rows (D14)"]},
                {"dataset_code": "D23", "source_category": "calibrated_derived", "rows": 2, "target_tables": ["seller_table_rows (D23)"]},
                {"dataset_code": "D24", "source_category": "calibrated_derived", "rows": 1, "target_tables": ["seller_table_rows (D24)"]},
                {"dataset_code": "D27", "source_category": "calibrated_derived", "rows": 2, "target_tables": ["seller_table_rows (D27)"]},
                {"dataset_code": "D34", "source_category": "calibrated_derived", "rows": 6, "target_tables": ["ai_visibility_runs"]},
                {"dataset_code": "LISTING_PACK", "source_category": "calibrated_derived", "rows": 2, "target_tables": []},
            ]
        }
        listing_pack = {
            "listing_claims": [
                {"country_code": "US", "selling_point": "leak_proof_seal", "listing_prominence": 0.92, "in_listing": True},
                {"country_code": "US", "selling_point": "compact_travel_fit", "listing_prominence": 0.25, "in_listing": False},
            ]
        }
        token_map = {
            DEV_TOKEN: {
                "tenant_id": "tenant_ws",
                "workspace_id": "ws_main",
                "user_id": "user_owner",
                "role": "admin",
            }
        }
        router = VocApiRouter(
            db,
            token_map,
            lineage_manifest=lineage_manifest,
            listing_pack=listing_pack,
        )
        srv = create_http_server(router, host="127.0.0.1", port=0)
        port = srv.server_address[1]
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{port}"
        finally:
            srv.shutdown()
            srv.server_close()


def run(base_url: str = DEFAULT_BASE_URL) -> int:
    runner = CheckRunner()
    errs = []
    with _extended_warmsprout_backend() as api_origin:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            pg = browser.new_page(viewport={"width": 1440, "height": 900})
            pg.on("pageerror", lambda e: errs.append(str(e)))
            route_api_to(pg, api_origin)

            # 1) Default formal workspace MUST run 100% pure real data (NO customer-facing mixed toggle bar!)
            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_selector('[data-testid="overview-extended-live"]', timeout=10000)
            runner.check(
                "正式工作区默认隐藏推算切换黄条（100% 纯真实数据模式）",
                pg.locator('[data-testid="data-lineage-bar"]').count() == 0,
            )
            runner.check(
                "默认纯真实模式下隐藏 D24 推算经营损失",
                pg.locator('[data-testid="overview-financial-loss"]').count() == 0,
            )
            runner.check(
                "默认纯真实模式下物流与 AI 回退为未接入，真实售前问答保持已接入",
                pg.locator('[data-testid="ext-card-logistics"]').get_attribute("data-connected") == "false"
                and pg.locator('[data-testid="ext-card-ai_visibility"]').get_attribute("data-connected") == "false"
                and pg.locator('[data-testid="ext-card-qa"]').get_attribute("data-connected") == "true",
            )

            # Isolated WarmSprout sample preview modal opens cleanly without polluting real metrics
            pg.locator('[data-testid="ext-preview-logistics"]').click()
            pg.wait_for_selector('[role="dialog"]', timeout=5000)
            modal_txt = pg.locator('[role="dialog"]').inner_text()
            runner.check(
                "未接入场景「查看示例效果」在独立弹窗内预览且明确标注示例数据",
                "示例数据" in modal_txt and "不计入" in modal_txt,
            )
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(200)

            # Verify Reports #8 is blocked in default real_only mode
            pg.goto(f"{base_url}/#/reports")
            pg.wait_for_selector('[data-template-code="8"][data-readiness="blocked"]', timeout=8000)
            runner.check(
                "默认纯真实模式下报告 #8 保持未接入阻断态",
                pg.locator('[data-template-code="8"]').get_attribute("data-readiness") == "blocked",
            )

            # 2) Non-production hidden URL parameter (?debug_preview=calibrated) enables internal preview
            pg.goto(f"{base_url}/#/workbench?debug_preview=calibrated")
            pg.wait_for_selector('[data-testid="data-lineage-bar"]', timeout=10000)
            bar_text = pg.locator('[data-testid="data-lineage-bar"]').inner_text()
            runner.check(
                "非生产隐藏预览参数启用演示预览条且零研发黑话",
                "演示样例" in bar_text and "因果校准推算" not in bar_text and "11 项推算表" not in bar_text,
            )
            runner.check("内部预览模式老板视角展示 D24 经营损失估算条", pg.locator('[data-testid="overview-financial-loss"]').is_visible())

            logi_card = pg.locator('[data-testid="ext-card-logistics"]')
            qa_card = pg.locator('[data-testid="ext-card-qa"]')
            ai_card = pg.locator('[data-testid="ext-card-ai_visibility"]')
            runner.check(
                "内部预览模式 3 项扩展场景全部解锁",
                logi_card.get_attribute("data-connected") == "true"
                and qa_card.get_attribute("data-connected") == "true"
                and ai_card.get_attribute("data-connected") == "true",
            )

            # Switch to Ops lens -> Ads pain callout visible
            pg.get_by_role("group", name="角色视角切换").get_by_role("button", name="运营").click()
            pg.wait_for_timeout(400)
            runner.check(
                "运营视角展示广告×口碑交叉预警条",
                pg.locator('[data-testid="overview-ads-pain-callout"]').is_visible(),
            )
            pg.get_by_role("group", name="角色视角切换").get_by_role("button", name="老板").click()
            pg.wait_for_timeout(300)

            # Reports #8 unlocks in hidden preview mode
            pg.goto(f"{base_url}/#/reports?debug_preview=calibrated")
            pg.wait_for_selector('[data-template-code="8"][data-readiness="ready"]', timeout=8000)
            runner.check(
                "内部预览模式下报告 #8 解锁就绪",
                pg.locator('[data-template-code="8"]').get_attribute("data-readiness") == "ready",
            )

            # 3) Connectors page dynamic unlock (preview mode)
            pg.goto(f"{base_url}/#/connectors?debug_preview=calibrated")
            pg.wait_for_selector('[data-testid="connectors-extensible-section"]', timeout=8000)
            conn_ext_text = pg.locator('[data-testid="connectors-extensible-section"]').inner_text()
            runner.check("数据源页在预览模式下动态展示已接入 3 / 3 项扩展监测能力", "已接入 3 / 3 项" in conn_ext_text)

            # 4) Single-Product detail Tabs 1, 2, 4 (preview mode)
            pg.goto(f"{base_url}/#/products/prod_ws_01?debug_preview=calibrated")
            pg.wait_for_selector('[data-testid="product-financial-loss-card"]', timeout=8000)
            runner.check("单品 Tab 1 展示 D24 退货与质保直接损失估算卡", True)

            # Tab 2: Listing diagnostics + Ads x Pain-Point
            pg.get_by_role("tab", name="卖点与竞品对比").click()
            pg.wait_for_timeout(500)
            runner.check(
                "单品 Tab 2 展示 Listing 过度承诺与埋没卖点诊断",
                pg.locator('[data-testid="product-listing-diagnostics"]').is_visible(),
            )
            runner.check(
                "单品 Tab 2 展示广告搜索词 × 口碑痛点交叉诊断",
                pg.locator('[data-testid="product-ads-pain-cross"]').is_visible(),
            )
            # Click Ads pain handoff button -> opens unified FindingDrawer
            pg.locator('[data-testid="product-ads-pain-cross"] button:has-text("核验痛点交给专家")').first.click()
            pg.wait_for_selector('[role="dialog"]', timeout=5000)
            runner.check("广告×痛点预警词支持一键拉起统一交接抽屉", pg.get_by_role("dialog").is_visible())
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(300)

            # Tab 4: Survey NPS + Multi-country + Batch RR + Logistics Matrix (also verify ?tab= direct deep link)
            pg.goto(f"{base_url}/#/products/prod_ws_01?tab=口碑与履约&debug_preview=calibrated")
            pg.wait_for_selector('[data-testid="product-survey-nps"]', timeout=8000)
            runner.check("单品 Tab 4 展示 D14 问卷锚点校准 NPS", True)
            runner.check(
                "单品 Tab 4 展示多站点本土化口碑对比",
                pg.locator('[data-testid="product-country-comparison"]').is_visible(),
            )
            runner.check(
                "单品 Tab 4 展示 D27 生产批次质量异常追踪",
                pg.locator('[data-testid="product-batch-anomalies"]').is_visible()
                and "BCH_WS_2511A" in pg.locator('[data-testid="product-batch-anomalies"]').inner_text(),
            )
            runner.check(
                "单品 Tab 4 展示站点与承运商物流异常矩阵",
                pg.locator('[data-testid="product-logistics-matrix"]').is_visible()
                and "UPS" in pg.locator('[data-testid="product-logistics-matrix"]').inner_text(),
            )

            runner.check("全流程 0 个前端 pageerror", len(errs) == 0, errs)
            browser.close()

    return runner.summary()


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage A+B extended capabilities E2E check.")
    parser.add_argument("--base", default=DEFAULT_BASE_URL)
    args = parser.parse_args()
    return run(args.base.rstrip("/"))


if __name__ == "__main__":
    sys.exit(main())
