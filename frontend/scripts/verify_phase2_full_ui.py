#!/usr/bin/env python3
"""
Phase 2 Full-Site Playwright Hard Gate (10 Mandatory Assertions).
Strictly READ-ONLY against live real DB at http://localhost:5179:
  - Never clicks 确认交给专家, L1-L4 switches, 立即更新, or upload buttons.
  - Uses timezone_id="Asia/Shanghai".
  - Runs across 1280x800 & 1440x900 (plus 800x800 for TopNav + Overview + overflow).
  - Assertion #10 runs axe-core (wcag2a/aa/21a/21aa/22aa) across 6 routes + drawer + modal.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

from playwright.sync_api import Page, sync_playwright

FRONTEND = Path(__file__).resolve().parent.parent
AXE_JS = FRONTEND / "node_modules" / "axe-core" / "axe.min.js"
AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]
DEFAULT_BASE = "http://localhost:5179"

NAV_ITEMS = ["总览", "商品", "查数", "效果回看", "报告"]
ROLES = ["老板", "产品", "品牌", "运营", "客服"]
DETAIL_TABS = ["健康与问题诊断", "卖点与竞品对比", "原话明细库", "口碑与履约"]
INTERNAL_CODE_RE = re.compile(r"\bD\d{2}\b|AGT-|MCP|SSOT|DIH|slot 0")


def wait_settled(page: Page, ms: int = 500) -> None:
    try:
        page.wait_for_load_state("networkidle", timeout=8000)
    except Exception:
        pass
    page.wait_for_timeout(ms)


def check_no_native_forms(page: Page) -> Dict[str, Any]:
    return page.evaluate(
        """() => {
            const selects = document.querySelectorAll('select').length;
            const visibleCheckboxes = [];
            for (const el of document.querySelectorAll('input[type="checkbox"]')) {
                const st = getComputedStyle(el);
                const r = el.getBoundingClientRect();
                const isSrOnly = el.classList.contains('sr-only');
                if (!isSrOnly && r.width >= 4 && r.height >= 4 && parseFloat(st.opacity || '1') > 0 && st.visibility !== 'hidden') {
                    visibleCheckboxes.push(el.getAttribute('aria-label') || el.id || 'unnamed');
                }
            }
            return { selects, visibleCheckboxes };
        }"""
    )


def check_debox(page: Page) -> Dict[str, Any]:
    return page.evaluate(
        """() => {
            const badBadges = [];
            for (const el of document.querySelectorAll('.sage-badge, .expandable-quote-toggle')) {
                const r = el.getBoundingClientRect();
                if (r.width === 0 || r.height === 0) continue;
                const bt = getComputedStyle(el).borderTopWidth;
                if (bt !== '0px') badBadges.push({ text: el.textContent?.trim().slice(0, 20), bt });
            }
            for (const el of document.querySelectorAll('button')) {
                const txt = el.textContent?.trim() || '';
                if (!txt.includes('立即更新')) continue;
                const r = el.getBoundingClientRect();
                if (r.width === 0 || r.height === 0) continue;
                const bt = getComputedStyle(el).borderTopWidth;
                if (bt !== '0px') badBadges.push({ text: txt.slice(0, 20), bt });
            }
            const badRiskBorders = [];
            for (const card of document.querySelectorAll('.risk-row-card, .sage-finding-card')) {
                const bl = parseFloat(getComputedStyle(card).borderLeftWidth || '0');
                if (bl > 1.1) badRiskBorders.push({ cls: card.className, bl });
            }
            const badQuoteNested = [];
            for (const q of document.querySelectorAll('.finding-card-quote')) {
                for (const desc of q.querySelectorAll('*')) {
                    const st = getComputedStyle(desc);
                    const maxB = Math.max(
                        parseFloat(st.borderTopWidth || '0'),
                        parseFloat(st.borderRightWidth || '0'),
                        parseFloat(st.borderBottomWidth || '0'),
                        parseFloat(st.borderLeftWidth || '0')
                    );
                    if (maxB > 0) badQuoteNested.push({ tag: desc.tagName, cls: desc.className, maxB });
                }
            }
            return { badBadges, badRiskBorders, badQuoteNested };
        }"""
    )


def check_tables(page: Page) -> Dict[str, Any]:
    return page.evaluate(
        """() => {
            const tables = Array.from(document.querySelectorAll('table.data-table')).filter(t => {
                const r = t.getBoundingClientRect();
                return r.width > 0 && r.height > 0;
            });
            const nonTabular = [];
            const verticalBorders = [];
            for (const t of tables) {
                for (const cell of t.querySelectorAll('th, td')) {
                    const r = cell.getBoundingClientRect();
                    if (r.width === 0 || r.height === 0) continue;
                    const st = getComputedStyle(cell);
                    if (!st.fontVariantNumeric.includes('tabular-nums')) {
                        nonTabular.push(cell.textContent?.trim().slice(0, 16));
                    }
                    if (parseFloat(st.borderLeftWidth || '0') > 0 || parseFloat(st.borderRightWidth || '0') > 0) {
                        verticalBorders.push({
                            text: cell.textContent?.trim().slice(0, 16),
                            bl: st.borderLeftWidth,
                            br: st.borderRightWidth,
                        });
                    }
                }
            }
            return { tableCount: tables.length, nonTabular: nonTabular.slice(0, 8), verticalBorders: verticalBorders.slice(0, 8) };
        }"""
    )


def check_nav_and_overflow(page: Page) -> Dict[str, Any]:
    return page.evaluate(
        """(items) => {
            const vw = window.innerWidth;
            const sw = document.documentElement.scrollWidth;
            const nav = document.querySelector('nav[aria-label="主导航"]');
            const missing = [];
            const clipped = [];
            for (const name of items) {
                const btn = nav ? Array.from(nav.querySelectorAll('button')).find(b => b.textContent?.trim() === name) : null;
                if (!btn) {
                    missing.push(name);
                    continue;
                }
                const r = btn.getBoundingClientRect();
                if (r.width === 0 || r.height === 0 || r.left < -1 || r.right > vw + 1) {
                    clipped.push({ name, left: Math.round(r.left), right: Math.round(r.right), vw });
                }
            }
            return { vw, sw, overflow: sw > vw + 1, missing, clipped };
        }""",
        NAV_ITEMS,
    )


def run_axe(page: Page, axe_source: str, label: str) -> List[Dict[str, Any]]:
    has_axe = page.evaluate("() => typeof window.axe !== 'undefined'")
    if not has_axe:
        page.evaluate(axe_source)
    res = page.evaluate(
        """async (tags) => {
            const out = await window.axe.run(document, { runOnly: { type: 'tag', values: tags } });
            return out.violations.map(v => ({
                id: v.id,
                impact: v.impact,
                nodes: v.nodes.length,
                sample: v.nodes[0]?.target?.join(' ') || '',
            }));
        }""",
        AXE_TAGS,
    )
    return [{"where": label, **item} for item in res]


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 2 Full-Site Playwright Hard Gate.")
    parser.add_argument("--base", default=DEFAULT_BASE)
    parser.add_argument("--screenshots-dir", default="", help="Optional directory to save verification screenshots")
    args = parser.parse_args()

    os.environ["NO_PROXY"] = "*"
    os.environ["no_proxy"] = "*"
    if args.screenshots_dir:
        os.makedirs(args.screenshots_dir, exist_ok=True)
    axe_source = AXE_JS.read_text(encoding="utf-8")

    console_errors: List[str] = []
    page_errors: List[str] = []

    results: Dict[int, tuple[bool, str, str]] = {}

    def record(num: int, name: str, ok: bool, detail: str) -> None:
        results[num] = (ok, name, detail)
        print(f"[{'PASS' if ok else 'FAIL'}] #{num:02d} {name} | {detail}")

    g1_issues: List[str] = []
    g2_issues: List[str] = []
    g3_detail = ""
    g3_ok = False
    g4_issues: List[str] = []
    g5_issues: List[str] = []
    g6_issues: List[str] = []
    g7_issues: List[str] = []
    g8_issues: List[str] = []
    g10_violations: List[Dict[str, Any]] = []

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800}, timezone_id="Asia/Shanghai")
        page = context.new_page()
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        def sweep_route(
            tag: str,
            url: str,
            check_table: bool = False,
            require_table: bool = False,
            shot_name: str = "",
            wait_selector: str = "",
        ) -> None:
            page.goto(url, wait_until="domcontentloaded")
            if wait_selector:
                page.wait_for_selector(wait_selector, timeout=15000)
            wait_settled(page, 650)
            f = check_no_native_forms(page)
            if f["selects"] > 0 or f["visibleCheckboxes"]:
                g1_issues.append(f"{tag}: selects={f['selects']}, cbs={f['visibleCheckboxes']}")
            db = check_debox(page)
            if db["badBadges"] or db["badRiskBorders"] or db["badQuoteNested"]:
                g4_issues.append(f"{tag}: {db}")
            nv = check_nav_and_overflow(page)
            if nv["overflow"] or nv["missing"] or nv["clipped"]:
                g6_issues.append(f"{tag}: {nv}")
            if check_table:
                tb = check_tables(page)
                if require_table and tb["tableCount"] == 0:
                    g5_issues.append(f"{tag}: missing .data-table")
                if tb["nonTabular"] or tb["verticalBorders"]:
                    g5_issues.append(f"{tag}: {tb}")
            if args.screenshots_dir and shot_name:
                page.screenshot(path=os.path.join(args.screenshots_dir, shot_name), full_page=False)

        # ---- 1280x800 MAIN PASS ----
        page.set_viewport_size({"width": 1280, "height": 800})
        sweep_route("1280/#/workbench", f"{args.base}/#/workbench", shot_name="p2_overview_1280.png", wait_selector=".kpi-pulse-tile")

        # Overview #3: no double filter card, 4-col metric grid alignment, 2-col opp grid
        ov_struct = page.evaluate(
            """() => {
                const hasFilterCard = Boolean(document.querySelector('.overview-filter-card'));
                const grids = Array.from(document.querySelectorAll('.finding-metric-grid:not(.finding-metric-grid--opp)')).slice(0, 3);
                const cols = grids.map(g => getComputedStyle(g).gridTemplateColumns.trim().split(/\\s+/).length);
                const lefts = grids.map(g => {
                    const cell2 = g.querySelectorAll('.finding-metric-cell')[1];
                    return cell2 ? Math.round(cell2.getBoundingClientRect().left) : -1;
                });
                const maxDiff = lefts.length >= 2 && !lefts.includes(-1) ? Math.max(...lefts) - Math.min(...lefts) : 999;
                const oppGrid = document.querySelector('.overview-opp-grid');
                const oppCols = oppGrid ? getComputedStyle(oppGrid).gridTemplateColumns.trim().split(/\\s+/).length : 0;
                return { hasFilterCard, cols, lefts, maxDiff, oppCols };
            }"""
        )
        g3_ok = (
            not ov_struct["hasFilterCard"]
            and len(ov_struct["cols"]) == 3
            and all(c == 4 for c in ov_struct["cols"])
            and ov_struct["maxDiff"] <= 2
            and ov_struct["oppCols"] == 2
        )
        g3_detail = json.dumps(ov_struct, ensure_ascii=False)

        # Overview #8 values
        ov_text = page.locator("body").inner_text()
        for token in ["4.21★", "3 项", "+49.9", "20:41"]:
            if token not in ov_text:
                g8_issues.append(f"overview missing {token}")

        # Overview #2 truncation check across 5 roles at 1280
        role_group = page.get_by_role("group", name="角色视角切换")
        for r in ROLES:
            role_group.get_by_role("button", name=r).click()
            page.wait_for_timeout(300)
            trunc = page.evaluate(
                """() => {
                    const bad = [];
                    const sels = ['.kpi-pulse-tile .kpi-pulse-label', '.kpi-pulse-tile .kpi-pulse-value', '.kpi-pulse-tile .kpi-pulse-sub', '.kpi-pulse-tile .sage-badge', '.finding-card-expert'];
                    for (const sel of sels) {
                        for (const el of document.querySelectorAll(sel)) {
                            const rect = el.getBoundingClientRect();
                            if (rect.width === 0 || rect.height === 0) continue;
                            if (el.scrollWidth > el.clientWidth + 1) {
                                bad.push({ sel, text: el.textContent?.trim().slice(0, 32), sw: el.scrollWidth, cw: el.clientWidth });
                            }
                        }
                    }
                    return bad;
                }"""
            )
            if trunc:
                g2_issues.append(f"role={r}: {trunc[:3]}")
        # Reset back to 老板
        role_group.get_by_role("button", name="老板").click()
        page.wait_for_timeout(300)
        g10_violations.extend(run_axe(page, axe_source, "#/workbench"))

        # Drawer #7 (READ-ONLY: open card with data-handoff-state="none", do NOT click 确认交给专家!)
        unhanded = page.locator("article[data-handoff-state='none']").first
        if unhanded.count() == 0:
            g7_issues.append("no unhanded risk card found")
        else:
            unhanded.locator("button.card-link-btn").click()
            page.wait_for_selector("[role=dialog]", timeout=5000)
            page.wait_for_timeout(350)
            dlg = page.get_by_role("dialog")
            df = check_no_native_forms(page)
            if df["selects"] > 0 or df["visibleCheckboxes"]:
                g1_issues.append(f"drawer: selects={df['selects']}, cbs={df['visibleCheckboxes']}")
            tabs = dlg.get_by_role("tab")
            if tabs.count() != 3:
                g7_issues.append(f"drawer tabs count={tabs.count()}")
            else:
                tabs.nth(1).click()
                page.wait_for_timeout(300)
                tabs.nth(2).click()
                page.wait_for_timeout(350)
                btn = dlg.get_by_role("button", name="确认交给专家")
                if btn.count() == 0 or not btn.is_visible():
                    g7_issues.append("确认交给专家 missing/invisible")
                else:
                    in_vp = page.evaluate(
                        """() => {
                            const b = document.querySelector('[data-testid="drawer-confirm-handoff-btn"]');
                            if (!b) return false;
                            const r = b.getBoundingClientRect();
                            return r.top >= 0 && r.bottom <= window.innerHeight + 1 && r.left >= 0 && r.right <= window.innerWidth + 1;
                        }"""
                    )
                    if not in_vp:
                        g7_issues.append("确认交给专家 outside viewport")
            if args.screenshots_dir:
                page.screenshot(path=os.path.join(args.screenshots_dir, "p2_drawer_1280.png"), full_page=False)
            g10_violations.extend(run_axe(page, axe_source, "drawer"))
            page.keyboard.press("Escape")
            page.wait_for_timeout(250)

        # Expert modal #7 (READ-ONLY: never toggle switches!)
        page.locator("header").get_by_role("button", name=re.compile("Sage App 专家")).first.click()
        page.wait_for_selector("[role=dialog]", timeout=5000)
        page.wait_for_timeout(300)
        mf = check_no_native_forms(page)
        if mf["selects"] > 0 or mf["visibleCheckboxes"]:
            g1_issues.append(f"expert-modal: selects={mf['selects']}, cbs={mf['visibleCheckboxes']}")
        exp_dlg = page.get_by_role("dialog")
        sw_labels = [
            exp_dlg.get_by_role("switch").nth(i).get_attribute("aria-label") or ""
            for i in range(exp_dlg.get_by_role("switch").count())
        ]
        if len(sw_labels) != 4 or not all(
            any(lbl.startswith(f"L{k} ") for lbl in sw_labels) for k in (1, 2, 3, 4)
        ):
            g7_issues.append(f"expert switches={sw_labels}")
        if "物理禁区" not in exp_dlg.inner_text():
            g7_issues.append("expert modal missing 物理禁区")
        if args.screenshots_dir:
            page.screenshot(path=os.path.join(args.screenshots_dir, "p2_expert_modal_1280.png"), full_page=False)
        g10_violations.extend(run_axe(page, axe_source, "expert-modal"))
        page.keyboard.press("Escape")
        page.wait_for_timeout(250)

        # #/products (both tabs)
        sweep_route(
            "1280/#/products",
            f"{args.base}/#/products",
            check_table=True,
            require_table=True,
            shot_name="p2_products_1280.png",
            wait_selector='[data-testid="products-health-ranking-table"]',
        )
        prod_txt = page.locator("body").inner_text()
        for tok in ["858", "49.5%", "38.5%", "12%"]:
            if tok not in prod_txt:
                g8_issues.append(f"products missing {tok}")
        g10_violations.extend(run_axe(page, axe_source, "#/products"))
        page.get_by_role("tab", name="1+10 竞品矩阵").click()
        wait_settled(page, 400)
        mt = check_tables(page)
        if mt["tableCount"] == 0 or mt["nonTabular"] or mt["verticalBorders"]:
            g5_issues.append(f"products-matrix: {mt}")
        if args.screenshots_dir:
            page.screenshot(path=os.path.join(args.screenshots_dir, "p2_products_matrix_1280.png"), full_page=False)

        # #/products/prod_own_bs03 (4 tabs)
        sweep_route(
            "1280/#/products/prod_own_bs03",
            f"{args.base}/#/products/prod_own_bs03",
            check_table=True,
            require_table=True,
            shot_name="p2_detail_tab1_1280.png",
            wait_selector='#product-tab-panel table.data-table',
        )
        # #2 Tab1 13/858 no truncation
        t1_trunc = page.evaluate(
            """() => {
                const hits = [];
                for (const el of document.querySelectorAll('span, td, div')) {
                    if (el.children.length > 0) continue;
                    const txt = el.textContent?.trim() || '';
                    if (!txt.includes('13/858')) continue;
                    if (el.scrollWidth > el.clientWidth + 1) {
                        hits.push({ txt, sw: el.scrollWidth, cw: el.clientWidth });
                    }
                }
                return { found: Array.from(document.querySelectorAll('*')).some(e => e.children.length === 0 && (e.textContent || '').includes('13/858')), hits };
            }"""
        )
        if not t1_trunc["found"]:
            g2_issues.append("Tab1: 13/858 not found")
        if t1_trunc["hits"]:
            g2_issues.append(f"Tab1 13/858 truncated: {t1_trunc['hits']}")
        g10_violations.extend(run_axe(page, axe_source, "#/products/prod_own_bs03"))
        for idx, tname in enumerate(DETAIL_TABS[1:], start=2):
            page.get_by_role("tab", name=tname).click()
            wait_settled(page, 400)
            f = check_no_native_forms(page)
            if f["selects"] > 0 or f["visibleCheckboxes"]:
                g1_issues.append(f"detail-tab{idx}: {f}")
            if tname in ("卖点与竞品对比", "口碑与履约"):
                tb = check_tables(page)
                if tb["nonTabular"] or tb["verticalBorders"]:
                    g5_issues.append(f"detail-tab{idx}: {tb}")

        # #/workbench/new?q=本品 1★ 公开差评
        sweep_route(
            "1280/#/workbench/new",
            f"{args.base}/#/workbench/new?q=本品%201★%20公开差评",
            shot_name="p2_query_1280.png",
            wait_selector='[data-testid="query-product-select"]',
        )
        page.wait_for_function(
            "() => (document.querySelector('[data-testid=\"query-product-select\"]')?.textContent || '').includes('·') || document.body.innerText.includes('110')",
            timeout=10000,
        )
        page.wait_for_timeout(1200)
        q_txt = page.locator("body").inner_text()
        if "2568" not in q_txt and "2,568" not in q_txt:
            # Check inside the SageSelect listbox for 全部监测商品（11 款 · 2568 条）
            page.locator('[data-testid="query-product-select"]').click()
            page.wait_for_timeout(250)
            opt_txt = page.locator('[role="listbox"]').inner_text() if page.locator('[role="listbox"]').count() else ""
            page.keyboard.press("Escape")
            if "2568" not in opt_txt and "2,568" not in opt_txt:
                g8_issues.append(f"query missing 2568 (opts={opt_txt[:80]})")
        g10_violations.extend(run_axe(page, axe_source, "#/workbench/new"))

        # #/actions
        sweep_route(
            "1280/#/actions",
            f"{args.base}/#/actions",
            shot_name="p2_actions_1280.png",
            wait_selector='[data-testid="action-list-card"]',
        )
        act_txt = page.locator("body").inner_text()
        if "62" not in act_txt or "67.4%" not in act_txt:
            g8_issues.append("actions missing 62 or 67.4%")
        g10_violations.extend(run_axe(page, axe_source, "#/actions"))

        # #/reports
        sweep_route(
            "1280/#/reports",
            f"{args.base}/#/reports",
            check_table=True,
            shot_name="p2_reports_1280.png",
            wait_selector='[data-template-code]',
        )
        page.wait_for_function("() => !document.body.innerText.includes('检测中')", timeout=10000)
        page.wait_for_timeout(300)
        if args.screenshots_dir:
            page.screenshot(path=os.path.join(args.screenshots_dir, "p2_reports_1280.png"), full_page=False)
        rep_cnt = page.locator("[data-template-code]").count()
        if rep_cnt != 8:
            g8_issues.append(f"reports TOC count={rep_cnt} (expected 8)")
        g10_violations.extend(run_axe(page, axe_source, "#/reports"))

        # #/connectors & #/sources
        sweep_route(
            "1280/#/connectors",
            f"{args.base}/#/connectors",
            shot_name="p2_connectors_1280.png",
            wait_selector='[data-testid="connectors-platform-grid"]',
        )
        conn_bad = INTERNAL_CODE_RE.findall(page.locator("body").inner_text())
        if conn_bad:
            g8_issues.append(f"connectors internal codes: {conn_bad[:5]}")
        g10_violations.extend(run_axe(page, axe_source, "#/connectors"))

        sweep_route(
            "1280/#/sources",
            f"{args.base}/#/sources",
            wait_selector='[data-testid="connectors-platform-grid"]',
        )
        src_bad = INTERNAL_CODE_RE.findall(page.locator("body").inner_text())
        if src_bad:
            g8_issues.append(f"sources internal codes: {src_bad[:5]}")

        # ---- 1440x900 PASS ----
        page.set_viewport_size({"width": 1440, "height": 900})
        for rpath, shot, ctbl, wsel in [
            ("#/workbench", "p2_overview_1440.png", False, ".kpi-pulse-tile"),
            ("#/products", "p2_products_1440.png", True, '[data-testid="products-health-ranking-table"]'),
            ("#/products/prod_own_bs03", "", True, '#product-tab-panel table.data-table'),
            ("#/workbench/new?q=本品%201★%20公开差评", "p2_query_1440.png", False, '[data-testid="query-product-select"]'),
            ("#/actions", "p2_actions_1440.png", False, '[data-testid="action-list-card"]'),
            ("#/reports", "p2_reports_1440.png", True, '[data-template-code]'),
            ("#/connectors", "p2_connectors_1440.png", False, '[data-testid="connectors-platform-grid"]'),
            ("#/sources", "", False, '[data-testid="connectors-platform-grid"]'),
        ]:
            sweep_route(f"1440/{rpath}", f"{args.base}/{rpath}", check_table=ctbl, shot_name=shot, wait_selector=wsel)

        # ---- 800x800 TopNav + Overview + Overflow ----
        page.set_viewport_size({"width": 800, "height": 800})
        sweep_route("800/#/workbench", f"{args.base}/#/workbench", shot_name="p2_overview_800.png", wait_selector=".kpi-pulse-tile")

        browser.close()

    record(1, "全站零原生 select / 可见原生 checkbox", len(g1_issues) == 0, "0 native controls" if not g1_issues else "; ".join(g1_issues[:4]))
    record(2, "1280px 零意外文本截断（5 角色 KPI + 专家名 + Tab1 13/858）", len(g2_issues) == 0, "0 truncations" if not g2_issues else "; ".join(g2_issues[:4]))
    record(3, "总览去双层大白盒 + 4 列纵向对齐 <=2px + 机会 2 列", g3_ok, g3_detail)
    record(4, "全站去框减噪（Badge/内联链接 0px 上框、主风险卡无粗左框、原话无嵌套框）", len(g4_issues) == 0, "all borderless" if not g4_issues else "; ".join(g4_issues[:4]))
    record(5, "全站无竖线表格 + tabular-nums", len(g5_issues) == 0, "all tables clean" if not g5_issues else "; ".join(g5_issues[:4]))
    record(6, "三档视口（800/1280/1440）顶栏 5 项全可见 + 零横向溢出", len(g6_issues) == 0, "all viewports clean" if not g6_issues else "; ".join(g6_issues[:4]))
    record(7, "抽屉 3 页签 + 吸顶主按钮 + 专家弹窗 L1-L4 开关与物理禁区", len(g7_issues) == 0, "drawer & modal verified" if not g7_issues else "; ".join(g7_issues[:4]))
    record(8, "全站核心口径零回退（4.21★/3项/+49.9/20:41/858/2568/62/67.4%/8卡/0代号）", len(g8_issues) == 0, "all baseline values matched" if not g8_issues else "; ".join(g8_issues[:5]))
    record(9, "零 Console Error 与零 Page Error", len(console_errors) == 0 and len(page_errors) == 0, f"console={len(console_errors)}, page={len(page_errors)}" + (f" | {console_errors[:2]} {page_errors[:2]}" if console_errors or page_errors else ""))
    record(10, "axe-core WCAG 2.0/2.1/2.2 A/AA 零违规（6 页 + 抽屉 + 弹窗）", len(g10_violations) == 0, "0 violations" if not g10_violations else json.dumps(g10_violations[:5], ensure_ascii=False))

    passed = sum(1 for ok, _, _ in results.values() if ok)
    if passed == 10:
        print("PHASE 2 FULL UI GATE PASSED: 10/10")
        return 0
    print(f"PHASE 2 FULL UI GATE FAILED: {passed}/10")
    return 1


if __name__ == "__main__":
    sys.exit(main())
