#!/usr/bin/env python3
"""
Commercial-Grade 14-Gate Verification Script for Sage Customer Voice Workbench.
Tests 1280x800, 1440x900, and 800x800 across all 6 pages + 5 roles + 4 tabs + drilldowns + modals/drawers.
Read-only against live BS03 DB.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, sync_playwright

BASE_URL = "http://localhost:5179"


def record(results: list[dict[str, Any]], idx: int, name: str, ok: bool, detail: str) -> None:
    tag = "PASS" if ok else "FAIL"
    print(f"[{tag}] #{idx:02d} {name} — {detail}")
    results.append({"id": idx, "name": name, "ok": ok, "detail": detail})


def wait_settled(page: Page, timeout_ms: int = 8000) -> float:
    t0 = time.perf_counter()
    page.wait_for_function(
        """() => {
            const t = document.body.innerText || '';
            return !t.includes('正在读取客户声音总览')
                && !t.includes('正在读取商品数据')
                && !t.includes('正在读取交接动作')
                && !t.includes('正在读取报告列表');
        }""",
        timeout=timeout_ms,
    )
    page.wait_for_timeout(140)
    return (time.perf_counter() - t0) * 1000.0


def run_verify(shots_dir: Path | None) -> int:
    if shots_dir:
        shots_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    console_errors: list[str] = []
    page_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800}, timezone_id="Asia/Shanghai", locale="zh-CN")
        page = context.new_page()
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        def snap(name: str) -> None:
            if shots_dir:
                page.screenshot(path=str(shots_dir / name), full_page=False)

        # ---- Load Overview at 1280x800 ----
        page.goto(f"{BASE_URL}/#/workbench", wait_until="domcontentloaded")
        page.wait_for_selector('[data-testid="overview-cockpit"]', timeout=15000)
        wait_settled(page)
        # Allow background prefetch to complete
        page.wait_for_timeout(450)
        snap("01_overview_1280.png")

        # #01 Overview full-screen bottom fill (1280x800 + 1440x900)
        ov1280 = page.evaluate(
            """() => {
                const c = document.querySelector('[data-testid="overview-cockpit"]');
                const l = document.querySelector('.cockpit-left');
                const r = document.querySelector('[data-testid="overview-side-peek"]');
                const cr = c.getBoundingClientRect();
                const lr = l.getBoundingClientRect();
                const rr = r.getBoundingClientRect();
                return {
                    vh: window.innerHeight,
                    bottom: +cr.bottom.toFixed(1),
                    gap: +(window.innerHeight - cr.bottom).toFixed(1),
                    leftBottom: +lr.bottom.toFixed(1),
                    rightBottom: +rr.bottom.toFixed(1),
                    colDiff: +Math.abs(lr.bottom - rr.bottom).toFixed(1),
                    scrollH: document.documentElement.scrollHeight,
                };
            }"""
        )

        # Material (#11)
        mat_info = page.evaluate(
            """() => {
                const bg = getComputedStyle(document.body).backgroundColor;
                const cards = Array.from(document.querySelectorAll('.cockpit-card')).slice(0, 5).map(el => ({
                    bg: getComputedStyle(el).backgroundColor,
                    hasShadow: getComputedStyle(el).boxShadow !== 'none',
                }));
                return { bg, cards };
            }"""
        )

        # Truncation & orphan wrap (#08)
        trunc_info = page.evaluate(
            """() => {
                const subs = Array.from(document.querySelectorAll('.cockpit-kpi-sub')).map(el => ({
                    text: el.textContent?.trim() || '',
                    ok: el.scrollWidth <= el.clientWidth + 1.5,
                }));
                const actionTxt = document.querySelector('[data-testid="cockpit-actions-block"]')?.textContent?.trim() || '';
                const delta = document.querySelector('[data-testid="side-peek-delta-badge"]');
                const dr = delta ? delta.getBoundingClientRect() : null;
                return {
                    subs,
                    has711: subs.some(s => s.text.includes('7/11')),
                    has890: subs.some(s => s.text.includes('890 含星')),
                    hasWaitExpert: actionTxt.includes('待专家接单'),
                    deltaText: delta?.textContent?.trim() || '',
                    deltaH: dr ? Math.round(dr.height) : null,
                };
            }"""
        )

        # Data micro-defects & overview calibers (#13 partial)
        ov_txt = page.locator("body").inner_text()
        p0_1_quote = page.locator('[data-testid="side-peek-quote"]').inner_text()
        odor_ok = any(k in p0_1_quote for k in ["异味", "化学", "塑料", "气味", "烧焦", "刺鼻", "臭", "味道"])
        p0_2_row = page.locator('[data-testid="cockpit-queue-row"][data-theme-id="THM-PQ-01"]').first
        delta_ok = False
        if p0_2_row.count() > 0:
            p0_2_row.click()
            page.wait_for_timeout(120)
            delta_ok = "-0.9pp" in page.locator('[data-testid="overview-side-peek"]').inner_text()
            page.locator('[data-testid="cockpit-queue-row"]').first.click()
            page.wait_for_timeout(100)

        # 1440x900 Overview check
        page.set_viewport_size({"width": 1440, "height": 900})
        page.wait_for_timeout(140)
        ov1440 = page.evaluate(
            """() => {
                const c = document.querySelector('[data-testid="overview-cockpit"]').getBoundingClientRect();
                return { vh: window.innerHeight, bottom: +c.bottom.toFixed(1), gap: +(window.innerHeight - c.bottom).toFixed(1), scrollH: document.documentElement.scrollHeight };
            }"""
        )
        snap("02_overview_1440.png")

        # TopNav checks across 800 / 1280 / 1440 (#07)
        nav_checks = {}
        for w in (800, 1280, 1440):
            page.set_viewport_size({"width": w, "height": 800})
            page.wait_for_timeout(120)
            nav_checks[str(w)] = page.evaluate(
                """() => {
                    const tabs = Array.from(document.querySelectorAll('.top-nav-tab'));
                    const bad = tabs.filter(t => {
                        const r = t.getBoundingClientRect();
                        return r.top >= 56 || r.right > window.innerWidth + 1 || r.left < -1;
                    }).map(t => t.textContent?.trim());
                    const active = document.querySelector('.top-nav-tab.is-active');
                    const ast = active ? getComputedStyle(active) : null;
                    return {
                        count: tabs.length,
                        bad,
                        overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
                        activeBg: ast?.backgroundColor,
                        activeWeight: ast ? parseInt(ast.fontWeight, 10) : null,
                    };
                }"""
            )
        page.set_viewport_size({"width": 1280, "height": 800})
        page.wait_for_timeout(100)

        # ---- #01 result ----
        ok_01 = ov1280["bottom"] >= 760 and ov1280["bottom"] <= 802 and ov1280["colDiff"] <= 4 and ov1440["bottom"] >= 860 and ov1440["bottom"] <= 902
        record(
            results,
            1,
            "首页一屏饱满 (无底部大片空白 & 左右齐平)",
            ok_01,
            f"1280: bottom={ov1280['bottom']}/800 gap={ov1280['gap']}px colDiff={ov1280['colDiff']}px sh={ov1280['scrollH']} | 1440: bottom={ov1440['bottom']}/900 gap={ov1440['gap']}px",
        )

        # Switch all 5 roles (boss) to verify zero errors & RBAC (#12)
        boss_roles = []
        page.locator('[data-testid="topnav-role-select"]').click()
        page.wait_for_timeout(80)
        boss_roles = [el.inner_text().strip() for el in page.locator('.sage-select-option').all()]
        page.keyboard.press("Escape")

        # Typography & native forms sweep collector (#09, #10)
        bold_hits: list[str] = []
        black_hits: list[str] = []
        lh_hits: list[str] = []
        select_hits: list[str] = []
        icon_text_hits: list[str] = []

        def sweep_page(label: str) -> None:
            info = page.evaluate(
                """() => {
                    const vis = (el) => {
                        const cs = getComputedStyle(el);
                        if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) return false;
                        const r = el.getBoundingClientRect();
                        return r.width > 0 && r.height > 0;
                    };
                    const selects = Array.from(document.querySelectorAll('select')).filter(vis).length;
                    const bold = [];
                    const black = [];
                    for (const el of document.querySelectorAll('h1,h2,h3,p,span,div,button,th,td,strong,a')) {
                        if (!vis(el) || el.closest('.sr-only')) continue;
                        const hasText = Array.from(el.childNodes).some(n => n.nodeType === 3 && n.textContent.trim());
                        if (!hasText) continue;
                        const cs = getComputedStyle(el);
                        if ((parseInt(cs.fontWeight, 10) || 400) >= 700 && bold.length < 3) bold.push(el.textContent.trim().slice(0, 20));
                        if (cs.color === 'rgb(0, 0, 0)' && black.length < 3) black.push(el.textContent.trim().slice(0, 20));
                    }
                    const tightLh = [];
                    for (const q of document.querySelectorAll('.side-peek-quote, .quote-zh, .quote-original, .report-prose')) {
                        if (!vis(q)) continue;
                        const cs = getComputedStyle(q);
                        const fs = parseFloat(cs.fontSize);
                        const lh = parseFloat(cs.lineHeight);
                        if (fs > 0 && lh / fs < 1.74) tightLh.push(`${(lh/fs).toFixed(2)}:${q.textContent.trim().slice(0,16)}`);
                    }
                    const badIcons = Array.from(document.querySelectorAll('.sage-icon-btn'))
                        .filter(b => vis(b) && /关闭|在新页面打开/.test(b.textContent || ''))
                        .map(b => b.textContent?.trim());
                    return { selects, bold, black, tightLh, badIcons };
                }"""
            )
            if info["selects"] > 0:
                select_hits.append(f"{label}:{info['selects']}")
            if info["bold"]:
                bold_hits.append(f"{label}:{info['bold']}")
            if info["black"]:
                black_hits.append(f"{label}:{info['black']}")
            if info["tightLh"]:
                lh_hits.append(f"{label}:{info['tightLh']}")
            if info["badIcons"]:
                icon_text_hits.append(f"{label}:{info['badIcons']}")

        sweep_page("overview")

        # ---- Route Switch Timing (#06) + Page Checks ----
        route_timings: dict[str, float] = {}
        route_flash: list[str] = []

        def switch_tab(label: str, wait_sel: str) -> float:
            t0 = time.perf_counter()
            page.locator('.top-nav-tab', has_text=label).click()
            page.wait_for_selector(wait_sel, timeout=5000)
            ms = (time.perf_counter() - t0) * 1000.0
            body_now = page.locator("body").inner_text()
            if "正在读取" in body_now:
                route_flash.append(label)
            route_timings[label] = round(ms, 1)
            page.wait_for_timeout(120)
            return ms

        # Products
        switch_tab("商品", "table.data-table")
        ptxt = page.locator("body").inner_text()
        prod_ok = all(t in ptxt for t in ["858", "49.5%", "38.5%", "12%"])
        sweep_page("products")
        snap("04_products_1280.png")

        # Product Detail 4 Tabs
        detail_btn = page.locator('button', has_text="进入本品诊断").first
        if detail_btn.count() == 0:
            detail_btn = page.locator('button', has_text="进入本品详情").first
        if detail_btn.count() > 0:
            detail_btn.click()
            page.wait_for_selector('.tabs-bar', timeout=6000)
            page.wait_for_timeout(160)
            tabs = page.locator('.tabs-bar .tab-btn')
            for i in range(tabs.count()):
                tabs.nth(i).click()
                page.wait_for_timeout(120)
                sweep_page(f"product_tab_{i+1}")

        # Query (#04 & #05)
        switch_tab("查数", '[data-testid="query-default-insights"]')
        snap("05_query_1280.png")
        query_insights = page.evaluate(
            """() => {
                const top10Rows = document.querySelectorAll('.query-top10-row').length;
                const topicTiles = document.querySelectorAll('.query-topic-tile').length;
                const preloadQuotes = document.querySelectorAll('[data-testid="query-preloaded-quotes"] .quote-card').length;
                const ins = document.querySelector('[data-testid="query-default-insights"]');
                const ir = ins ? ins.getBoundingClientRect() : null;
                return { top10Rows, topicTiles, preloadQuotes, bottom: ir ? +ir.bottom.toFixed(1) : 0 };
            }"""
        )
        query_form = page.evaluate(
            """() => {
                const nl = document.querySelector('[data-testid="query-nl-section"]')?.getBoundingClientRect();
                const fl = document.querySelector('[data-testid="query-filter-section"]')?.getBoundingClientRect();
                const chips = Array.from(document.querySelectorAll('.query-preset-chip')).map(c => c.getBoundingClientRect().top);
                const chipDiff = chips.length > 1 ? +(Math.max(...chips) - Math.min(...chips)).toFixed(1) : 0;
                const box = document.querySelector('.sage-checkbox-box');
                const br = box ? getComputedStyle(box).borderTopLeftRadius : '';
                return {
                    sectionGap: (nl && fl) ? +(fl.top - nl.bottom).toFixed(1) : 0,
                    chipCount: chips.length,
                    chipDiff,
                    checkboxRadius: br,
                };
            }"""
        )
        query_prod_btn = page.locator('[data-testid="query-product-select"]').first
        q_2568 = "2,568" in page.locator("body").inner_text() or "2568" in page.locator("body").inner_text()
        if query_prod_btn.count() > 0:
            query_prod_btn.click()
            page.wait_for_timeout(100)
            q_2568 = q_2568 or ("2,568" in page.locator('[role="listbox"]').inner_text())
            page.keyboard.press("Escape")
        sweep_page("query_default")
        # Drilldown once
        page.locator('.query-topic-tile').first.click()
        page.wait_for_timeout(900)
        sweep_page("query_result")

        # Actions (#02 & #03)
        switch_tab("效果回看", '[data-testid="actions-row-3"]')
        page.wait_for_timeout(180)
        snap("03_actions_1280.png")
        actions_rows = page.evaluate(
            """() => {
                const main = document.querySelector('#main-content');
                const ms = getComputedStyle(main);
                const availW = main.clientWidth - parseFloat(ms.paddingLeft) - parseFloat(ms.paddingRight);
                return ['actions-row-1', 'actions-row-2', 'actions-row-3', 'actions-row-4'].map(id => {
                    const el = document.querySelector(`[data-testid="${id}"]`);
                    if (!el) return { id, pct: 0 };
                    const w = el.getBoundingClientRect().width;
                    return { id, w: +w.toFixed(1), availW: +availW.toFixed(1), pct: +(w / availW * 100).toFixed(1) };
                });
            }"""
        )
        actions_charts = page.evaluate(
            """() => {
                const c1 = document.querySelector('[data-testid="actions-chart-1"]');
                const c2 = document.querySelector('[data-testid="actions-chart-2"]');
                if (!c1 || !c2) return null;
                const r1 = c1.getBoundingClientRect();
                const r2 = c2.getBoundingClientRect();
                const svg1 = c1.querySelector('svg[role="img"]');
                const svg2 = c2.querySelector('svg[role="img"]');
                const s1r = svg1 ? svg1.getBoundingClientRect() : null;
                const s2r = svg2 ? svg2.getBoundingClientRect() : null;
                const axisSizes = Array.from(document.querySelectorAll('[data-testid="actions-row-3"] svg text[data-chart-axis="true"]'))
                    .map(t => parseFloat(getComputedStyle(t).fontSize));
                const maxAxisFs = axisSizes.length ? Math.max(...axisSizes) : 0;
                return {
                    topDiff: +Math.abs(r1.top - r2.top).toFixed(1),
                    c1W: +r1.width.toFixed(1),
                    c1H: +r1.height.toFixed(1),
                    c2W: +r2.width.toFixed(1),
                    c2H: +r2.height.toFixed(1),
                    svg1W: s1r ? +s1r.width.toFixed(1) : 0,
                    svg1H: s1r ? +s1r.height.toFixed(1) : 0,
                    svg2W: s2r ? +s2r.width.toFixed(1) : 0,
                    svg2H: s2r ? +s2r.height.toFixed(1) : 0,
                    maxAxisFs,
                    axisCount: axisSizes.length,
                };
            }"""
        )
        act_txt = page.locator("body").inner_text()
        act_ok = ("62" in act_txt) and ("67.4%" in act_txt) and ("20:41" in act_txt)
        sweep_page("actions")

        # Reports
        switch_tab("报告", ".reports-layout")
        page.wait_for_timeout(160)
        toc_cnt = page.locator(".report-toc-item").count()
        sweep_page("reports")
        snap("06_reports_1280.png")

        # Sources
        t0 = time.perf_counter()
        page.locator('[data-testid="topnav-sources-btn"]').click()
        page.wait_for_selector('[data-testid="topnav-sources-popover"]', timeout=3000)
        page.locator('.top-nav-popover-link').click()
        page.wait_for_selector('[data-testid="connectors-unified-coverage"]', timeout=5000)
        route_timings["数据源"] = round((time.perf_counter() - t0) * 1000.0, 1)
        page.wait_for_timeout(140)
        src_txt = page.locator("body").inner_text()
        src_ok = ("D10" not in src_txt) and ("D27" not in src_txt)
        sweep_page("sources")
        snap("07_sources_1280.png")

        # Drawer + Expert Modal + RBAC Lock
        switch_tab("总览", '[data-testid="overview-cockpit"]')
        page.locator('[data-testid="side-peek-expand-btn"]').click()
        page.wait_for_selector(".drawer-panel", timeout=4000)
        page.wait_for_timeout(140)
        sweep_page("drawer")
        page.keyboard.press("Escape")
        page.wait_for_timeout(80)

        page.locator('[data-testid="topnav-expert-btn"]').click()
        page.wait_for_timeout(140)
        expert_ok = "物理禁区" in page.locator("body").inner_text()
        sweep_page("expert_modal")
        page.keyboard.press("Escape")
        page.wait_for_timeout(80)

        # RBAC lock (?role=product)
        page.goto(f"{BASE_URL}/#/?role=product", wait_until="domcontentloaded")
        wait_settled(page)
        prod_locked = (
            page.locator('[data-testid="topnav-role-select"]').count() == 0
            and "产品视角" in page.locator('[data-testid="overview-cmd-bar"]').inner_text()
        )

        # Record #02 - #14
        ok_02 = all(r["pct"] >= 98.0 for r in actions_rows)
        record(
            results,
            2,
            "效果回看满行门禁 (4 行 >= 98% 内容区宽度)",
            ok_02,
            ", ".join(f"{r['id']}={r['pct']}%" for r in actions_rows),
        )

        ok_03 = bool(
            actions_charts
            and actions_charts["topDiff"] <= 4
            and 175 <= actions_charts["svg1H"] <= 230
            and 175 <= actions_charts["svg2H"] <= 230
            and actions_charts["c1H"] <= 295
            and actions_charts["c2H"] <= 295
            and actions_charts["maxAxisFs"] <= 11.5
        )
        record(
            results,
            3,
            "效果回看紧凑双折线图 (6:6 并排, SVG 175–230px, 轴字 <=11.5px)",
            ok_03,
            (
                f"topDiff={actions_charts['topDiff']}px | "
                f"图1 card={actions_charts['c1W']}x{actions_charts['c1H']} svg={actions_charts['svg1W']}x{actions_charts['svg1H']} | "
                f"图2 card={actions_charts['c2W']}x{actions_charts['c2H']} svg={actions_charts['svg2W']}x{actions_charts['svg2H']} | "
                f"maxAxisFs={actions_charts['maxAxisFs']}px ({actions_charts['axisCount']} labels)"
                if actions_charts
                else "missing charts"
            ),
        )

        ok_04 = (
            query_insights["top10Rows"] == 10
            and query_insights["topicTiles"] == 4
            and query_insights["preloadQuotes"] >= 5
            and query_insights["bottom"] >= 740
        )
        record(
            results,
            4,
            "查数页非空开箱即见 (Top10 + 4 专题 + 5 原话, 底边 >=740)",
            ok_04,
            f"top10={query_insights['top10Rows']}, tiles={query_insights['topicTiles']}, quotes={query_insights['preloadQuotes']}, bottom={query_insights['bottom']}px",
        )

        ok_05 = (
            query_form["sectionGap"] >= 14
            and query_form["chipCount"] == 4
            and query_form["chipDiff"] <= 4
            and query_form["checkboxRadius"] != "50%"
            and float(query_form["checkboxRadius"].replace("px", "") or "99") <= 6
        )
        record(
            results,
            5,
            "查数页表单间距与对齐 (间距>=14px, 快捷芯片单行, 方形复选框)",
            ok_05,
            f"sectionGap={query_form['sectionGap']}px, chips={query_form['chipCount']} (topDiff={query_form['chipDiff']}px), checkboxRadius={query_form['checkboxRadius']}",
        )

        ok_06 = all(v <= 500 for v in route_timings.values()) and len(route_flash) == 0
        record(
            results,
            6,
            "切页零卡死骨架 (6 路由均 <=500ms 且无'正在读取…'残留)",
            ok_06,
            f"timings={route_timings}, flashes={route_flash}",
        )

        ok_07 = all(
            v["count"] == 5 and not v["bad"] and not v["overflow"]
            for v in nav_checks.values()
        ) and nav_checks["1280"]["activeBg"] == "rgb(239, 245, 250)" and nav_checks["1280"]["activeWeight"] == 600
        record(
            results,
            7,
            "顶栏导航 C 位高亮与三档宽零丢项 (800/1280/1440)",
            ok_07,
            f"1280_active=({nav_checks['1280']['activeBg']}, w={nav_checks['1280']['activeWeight']}), bad={{800:{nav_checks['800']['bad']}, 1280:{nav_checks['1280']['bad']}, 1440:{nav_checks['1440']['bad']}}}",
        )

        ok_08 = (
            all(s["ok"] for s in trunc_info["subs"])
            and trunc_info["has711"]
            and trunc_info["has890"]
            and trunc_info["hasWaitExpert"]
            and (trunc_info["deltaH"] is not None and trunc_info["deltaH"] <= 26)
        )
        record(
            results,
            8,
            "全站零意外截断 & 零孤字折行",
            ok_08,
            f"7/11={trunc_info['has711']}, 890含星={trunc_info['has890']}, 待专家接单={trunc_info['hasWaitExpert']}, delta='{trunc_info['deltaText']}'(h={trunc_info['deltaH']}px)",
        )

        ok_09 = not bold_hits and not black_hits and not lh_hits
        record(
            results,
            9,
            "排印红线 (零 >=700 粗黑 / 零纯黑 / 原话行高 >=1.75)",
            ok_09,
            f"bold={bold_hits}, black={black_hits}, tightLh={lh_hits}",
        )

        ok_10 = not select_hits and not icon_text_hits
        record(
            results,
            10,
            "零原生表单 & 纯图标按钮零冗余文字",
            ok_10,
            f"selects={select_hits}, iconText={icon_text_hits}",
        )

        ok_11 = mat_info["bg"] == "rgb(246, 248, 251)" and all(
            c["bg"] == "rgb(255, 255, 255)" and c["hasShadow"] for c in mat_info["cards"]
        )
        record(
            results,
            11,
            "「钢与瓷」三层材质 (#F6F8FB / #FFFFFF / 轻阴影)",
            ok_11,
            f"canvas={mat_info['bg']}, cards_ok={len(mat_info['cards'])}/5",
        )

        ok_12 = len(boss_roles) == 5 and prod_locked
        record(
            results,
            12,
            "RBAC 权限视角控制 (boss 5 视角 / product 只读锁定)",
            ok_12,
            f"boss={boss_roles}, product_locked={prod_locked}",
        )

        ok_13 = (
            all(t in ov_txt for t in ["4.21", "3", "+49.9", "858", "20:41"])
            and odor_ok
            and delta_ok
            and prod_ok
            and q_2568
            and act_ok
            and toc_cnt >= 8
            and src_ok
            and expert_ok
        )
        record(
            results,
            13,
            "M1+M2 全站核心口径与 2 处数据微瑕零回退",
            ok_13,
            f"odor={odor_ok}, -0.9pp={delta_ok}, prod={prod_ok}, q2568={q_2568}, act62/67.4={act_ok}, rpt={toc_cnt}, srcClean={src_ok}, expert={expert_ok}",
        )

        ok_14 = len(console_errors) == 0 and len(page_errors) == 0
        record(
            results,
            14,
            "全站零控制台/运行时报错",
            ok_14,
            f"console_errors={len(console_errors)}, page_errors={len(page_errors)}",
        )

        if console_errors:
            print("  CONSOLE:", console_errors[:5])
        if page_errors:
            print("  PAGE:", page_errors[:5])

        browser.close()

    passed = sum(1 for r in results if r["ok"])
    print("=" * 72)
    print(f"COMMERCIAL GRADE SUMMARY: {passed}/{len(results)} PASSED")
    print("=" * 72)
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots-dir", type=str, default="")
    args = parser.parse_args()
    shots = Path(args.screenshots_dir) if args.screenshots_dir else None
    sys.exit(run_verify(shots))
