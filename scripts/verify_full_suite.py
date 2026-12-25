#!/usr/bin/env python3
"""
Permanent Consolidated Regression Suite for Sage Customer Voice Workbench.

Covers:
  1. Horizontal overflow gate across 1024x768, 1280x800, 1440x900 on all 7 routes:
     /workbench, /products, /products?section=compare, /query, /actions, /reports, /reports?view=present
  2. Sprint 4 Item 3: TopNav SKU & Competitor Quick Switcher (BS03 + 10 competitors -> 1v1 jump)
  3. Sprint 4 Item 2: QueryPage Self-Serve Bench (slice metrics, ! hover popover, competitor 1v1 CTA)
  4. Sprint 4 Item 1: ActionsPage Closure Loop (task switcher, MetricHint, notes display)
  5. Sprint 4 Item 4: 1024x768 split-screen layout (single-row TopNav <= 76px, zero overflow)
  6. Sprint 3 Regressions: ! hover portal, 1v1 tab, Overview keyboard ArrowDown/ArrowRight,
     5-role focus (品牌), Reports ?view=present hiding TopNav & TOC
  7. Global hygiene: 0 console errors, 0 page errors, 0 HTTP >= 400
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

DEFAULT_BASE = os.environ.get("BASE_URL", "http://localhost:5179").rstrip("/")
DEFAULT_SHOT_DIR = Path(
    os.environ.get(
        "SHOT_DIR",
        "/Users/ll/.gemini/antigravity/brain/73311d40-f482-41e9-b197-3abde54b83d3",
    )
)

VIEWPORTS = [
    (1024, 768),
    (1280, 800),
    (1440, 900),
]

MAIN_ROUTES = [
    ("overview", "/#/workbench", '[data-testid="overview-decision-os"]'),
    ("products", "/#/products", '[data-testid="products-health-ranking-table"]'),
    ("products_compare", "/#/products?section=compare", '[data-testid="products-compare-panel"]'),
    ("query", "/#/query", '[data-testid="query-filter-section"]'),
    ("actions", "/#/actions", '[data-testid="actions-telemetry-strip"]'),
    ("reports", "/#/reports", '[data-testid="report-present-btn"], [data-testid="report-template-workspace"]'),
    ("reports_present", "/#/reports?view=present", '[data-testid="report-present-bar"]'),
]


class GateRunner:
    def __init__(self) -> None:
        self.results: list[dict] = []

    def record(self, name: str, ok: bool, detail: str = "") -> None:
        self.results.append({"name": name, "ok": bool(ok), "detail": detail})
        tag = "PASS" if ok else "FAIL"
        suffix = f" :: {detail}" if detail else ""
        print(f"[{tag}] {name}{suffix}", flush=True)

    @property
    def passed(self) -> int:
        return sum(1 for r in self.results if r["ok"])

    @property
    def failed(self) -> int:
        return sum(1 for r in self.results if not r["ok"])


def attach_error_listeners(page):
    console_errors: list[str] = []
    page_errors: list[str] = []
    http_errors: list[str] = []

    page.on(
        "console",
        lambda m: console_errors.append(m.text) if m.type == "error" else None,
    )
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.on(
        "response",
        lambda r: http_errors.append(f"{r.status} {r.request.method} {r.url}")
        if r.status >= 400
        else None,
    )
    return console_errors, page_errors, http_errors


def check_overflow_and_topnav(page, is_present: bool) -> dict:
    return page.evaluate(
        """(isPresent) => {
            const docEl = document.documentElement;
            const sw = docEl.scrollWidth;
            const iw = window.innerWidth;
            const overflowPx = sw - iw;
            let topnav = null;
            if (!isPresent) {
                const hdr = document.querySelector('.os-topnav');
                if (hdr) {
                    const hr = hdr.getBoundingClientRect();
                    const pills = Array.from(hdr.querySelectorAll('.os-nav-pill'));
                    const pillTops = pills.map(p => Math.round(p.getBoundingClientRect().top));
                    const uniqueTops = Array.from(new Set(pillTops));
                    const addBtn = hdr.querySelector('[data-testid="topnav-add-monitor-btn"]');
                    const addR = addBtn ? addBtn.getBoundingClientRect() : null;
                    topnav = {
                        height: Math.round(hr.height * 10) / 10,
                        singleRowPills: uniqueTops.length <= 1,
                        pillTops: uniqueTops,
                        addBtnRight: addR ? Math.round(addR.right) : null,
                        addBtnFits: addR ? addR.right <= iw + 1 : true,
                    };
                }
            }
            return {
                scrollWidth: sw,
                innerWidth: iw,
                overflowPx,
                okOverflow: sw <= iw + 1,
                topnav,
            };
        }""",
        is_present,
    )


def select_sage_option(page, trigger_selector: str, option_text_substring: str) -> str:
    trigger = page.locator(trigger_selector).first
    trigger.click()
    page.wait_for_selector('[role="option"]', timeout=5000)
    options = page.locator('[role="option"]')
    count = options.count()
    for i in range(count):
        txt = options.nth(i).inner_text().strip()
        if option_text_substring in txt:
            options.nth(i).click()
            return txt
    raise AssertionError(f"Option containing '{option_text_substring}' not found in {trigger_selector}")


def verify_popover_in_viewport(page, trigger_locator, vw: int, vh: int) -> dict:
    trigger_locator.scroll_into_view_if_needed()
    trigger_locator.hover()
    pop = page.locator('[data-testid="metric-hint-popover"]').first
    pop.wait_for(state="visible", timeout=5000)
    page.wait_for_timeout(150)
    box = pop.bounding_box()
    if not box:
        return {"ok": False, "error": "no bounding box"}
    ok = (
        box["x"] >= -1
        and box["y"] >= -1
        and (box["x"] + box["width"]) <= vw + 1
        and (box["y"] + box["height"]) <= vh + 1
        and box["width"] > 80
        and box["height"] > 30
    )
    # Move mouse away to dismiss
    page.mouse.move(4, 4)
    page.wait_for_timeout(200)
    return {
        "ok": ok,
        "box": {k: round(v, 1) for k, v in box.items()},
        "viewport": [vw, vh],
    }


def run_suite(base_url: str, shot_dir: Path) -> int:
    shot_dir.mkdir(parents=True, exist_ok=True)
    runner = GateRunner()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # ────────────────────────────────────────────────────────────────────
        # PHASE 1: Horizontal overflow + TopNav single-row across 1024/1280/1440
        # ────────────────────────────────────────────────────────────────────
        for vw, vh in VIEWPORTS:
            tag = f"{vw}x{vh}"
            ctx = browser.new_context(viewport={"width": vw, "height": vh})
            page = ctx.new_page()
            console_errors, page_errors, http_errors = attach_error_listeners(page)

            overflow_issues = []
            topnav_issues = []
            route_summary = {}

            for route_name, route_hash, wait_sel in MAIN_ROUTES:
                page.goto(f"{base_url}{route_hash}", wait_until="networkidle")
                page.wait_for_selector(wait_sel, timeout=15000)
                page.wait_for_timeout(320)
                is_present = route_name == "reports_present"
                m = check_overflow_and_topnav(page, is_present)
                route_summary[route_name] = {
                    "sw": m["scrollWidth"],
                    "iw": m["innerWidth"],
                    "navH": m["topnav"]["height"] if m["topnav"] else None,
                }
                if not m["okOverflow"]:
                    overflow_issues.append(f"{route_name}(sw={m['scrollWidth']}>iw={m['innerWidth']})")
                if not is_present and m["topnav"]:
                    if m["topnav"]["height"] > 76 or not m["topnav"]["singleRowPills"] or not m["topnav"]["addBtnFits"]:
                        topnav_issues.append(f"{route_name}({m['topnav']})")

                # Capture Sprint 4 Item 4 screenshot on 1024x768 compare view
                if vw == 1024 and route_name == "products_compare":
                    page.screenshot(
                        path=str(shot_dir / "sprint4_1024_overview_and_compare.png"),
                        full_page=False,
                    )

            runner.record(
                f"[{tag}] Horizontal overflow gate (7 routes, sw <= iw+1)",
                len(overflow_issues) == 0,
                json.dumps(route_summary, ensure_ascii=False)
                if not overflow_issues
                else f"OVERFLOW: {overflow_issues}",
            )
            runner.record(
                f"[{tag}] TopNav single-row & <=76px height (6 non-present routes)",
                len(topnav_issues) == 0,
                "all single-row <=76px" if not topnav_issues else f"ISSUES: {topnav_issues}",
            )
            runner.record(
                f"[{tag}] Sweep zero console/page/HTTP>=400 errors",
                len(console_errors) == 0 and len(page_errors) == 0 and len(http_errors) == 0,
                f"console={len(console_errors)}, page={len(page_errors)}, http={len(http_errors)}"
                + (f" | {console_errors[:2]} {page_errors[:2]} {http_errors[:2]}" if (console_errors or page_errors or http_errors) else ""),
            )
            ctx.close()

        # ────────────────────────────────────────────────────────────────────
        # PHASE 2: Interactive Feature & Sprint 3/4 Regression Suite (1280x800)
        # ────────────────────────────────────────────────────────────────────
        vw, vh = 1280, 800
        ctx = browser.new_context(viewport={"width": vw, "height": vh})
        page = ctx.new_page()
        console_errors, page_errors, http_errors = attach_error_listeners(page)

        # 2A. Sprint 4 Item 3: TopNav SKU & Competitor Quick Switcher
        page.goto(f"{base_url}/#/workbench", wait_until="networkidle")
        page.wait_for_selector('[data-testid="topnav-sku-select"]', timeout=15000)
        page.wait_for_timeout(350)
        page.locator('[data-testid="topnav-sku-select"]').click()
        popover = page.locator('[data-testid="topnav-sku-popover"]')
        popover.wait_for(state="visible", timeout=5000)
        page.wait_for_timeout(200)

        comp_1v1_btns = popover.locator('[data-testid^="topnav-comp-compare-"]')
        comp_count = comp_1v1_btns.count()
        own_text = popover.inner_text()
        has_own = "主力本品" in own_text and ("BS03" in own_text or "KleanPal" in own_text)
        page.screenshot(path=str(shot_dir / "sprint4_topnav_sku_switcher.png"), full_page=False)

        first_comp_btn = comp_1v1_btns.first
        first_comp_testid = first_comp_btn.get_attribute("data-testid") or ""
        first_comp_id = first_comp_testid.replace("topnav-comp-compare-", "")
        first_comp_btn.click()
        page.wait_for_selector('[data-testid="products-compare-panel"]', timeout=10000)
        page.wait_for_timeout(300)
        current_hash = page.evaluate("() => window.location.hash")
        nav_ok = "section=compare" in current_hash and f"comp={first_comp_id}" in current_hash

        runner.record(
            "Sprint 4 Item 3 — TopNav SKU Switcher (BS03 + 10 comps -> 1v1 jump)",
            has_own and comp_count == 10 and nav_ok,
            f"hasOwn={has_own}, compCount={comp_count}, target={first_comp_id}, hash={current_hash}",
        )

        # 2B. Sprint 4 Item 2: QueryPage Self-Serve Bench
        page.goto(f"{base_url}/#/query", wait_until="networkidle")
        page.wait_for_selector('[data-testid="query-quick-presets"]', timeout=15000)
        page.wait_for_timeout(300)

        # Click first preset to trigger live results
        page.locator('[data-testid="query-quick-presets"] button').first.click()
        page.wait_for_selector('[data-testid="query-sticky-summary-bar"]', timeout=15000)
        page.wait_for_selector('[data-testid="query-slice-metrics"]', timeout=10000)
        page.wait_for_timeout(350)

        slice_metrics_text = page.locator('[data-testid="query-slice-metrics"]').inner_text().strip()
        hint_btn = page.locator('[data-testid="metric-hint-query_slice_caliber"]').first
        hint_res = verify_popover_in_viewport(page, hint_btn, vw, vh)

        # Select a specific competitor product -> query-compare-1v1-btn appears
        chosen_comp_label = select_sage_option(page, '[data-testid="query-product-select"]', "【竞品】")
        page.wait_for_selector('[data-testid="query-compare-1v1-btn"]', timeout=15000)
        page.wait_for_timeout(350)
        page.screenshot(path=str(shot_dir / "sprint4_query_bench.png"), full_page=False)

        page.locator('[data-testid="query-compare-1v1-btn"]').click()
        page.wait_for_selector('[data-testid="products-compare-panel"]', timeout=10000)
        page.wait_for_timeout(250)
        query_jump_hash = page.evaluate("() => window.location.hash")
        query_jump_ok = "section=compare" in query_jump_hash and "comp=" in query_jump_hash

        runner.record(
            "Sprint 4 Item 2 — QueryPage slice metrics + ! popover + comp 1v1 CTA",
            bool(slice_metrics_text) and hint_res["ok"] and query_jump_ok,
            f"metrics='{slice_metrics_text[:40]}', hintOk={hint_res['ok']}, comp='{chosen_comp_label[:24]}', jumpHash='{query_jump_hash}'",
        )

        # 2C. Sprint 4 Item 1: ActionsPage Closure Loop
        page.goto(f"{base_url}/#/actions", wait_until="networkidle")
        page.wait_for_selector('[data-testid="actions-task-switcher"]', timeout=15000)
        page.wait_for_timeout(350)

        switcher = page.locator('[data-testid="actions-task-switcher"]')
        pills = switcher.locator(".actions-task-pill")
        pill_count = pills.count()
        active_pill_count = switcher.locator(".actions-task-pill.is-active").count()

        # Verify notes box renders cleanly (or open note composer and verify it's interactive)
        notes_visible = page.locator('[data-testid="actions-notes-box"]').count() > 0
        actions_hint = page.locator('[data-testid="metric-hint-public_issue_rate"]').first
        actions_hint_res = verify_popover_in_viewport(page, actions_hint, vw, vh)

        # Toggle note composer to verify interactive UI without mutating local dev DB
        note_toggle_btn = page.get_by_role("button", name="追加补充说明")
        note_composer_ok = False
        if note_toggle_btn.count() > 0:
            note_toggle_btn.click()
            page.wait_for_timeout(150)
            note_input = page.get_by_label("追加交接单补充说明")
            note_composer_ok = note_input.is_visible()
            page.get_by_role("button", name="收起备注").click()
            page.wait_for_timeout(150)

        if pill_count > 1:
            pills.nth(1).click()
            page.wait_for_timeout(200)
            pills.nth(0).click()
            page.wait_for_timeout(200)

        page.screenshot(path=str(shot_dir / "sprint4_actions_loop.png"), full_page=False)

        runner.record(
            "Sprint 4 Item 1 — ActionsPage task switcher + notes + MetricHint",
            pill_count >= 1 and active_pill_count == 1 and actions_hint_res["ok"] and (notes_visible or note_composer_ok),
            f"pills={pill_count}, active={active_pill_count}, notesBox={notes_visible}, composer={note_composer_ok}, hintOk={actions_hint_res['ok']}",
        )

        # 2D. Sprint 3 Regression: 1v1 对比 tab on ProductsPage
        page.goto(f"{base_url}/#/products", wait_until="networkidle")
        page.wait_for_selector('[data-testid="products-health-ranking-table"]', timeout=15000)
        page.wait_for_timeout(250)
        tab_1v1 = page.get_by_role("tab", name="1v1 对比")
        if tab_1v1.count() == 0:
            tab_1v1 = page.get_by_role("button", name="1v1 对比")
        tab_1v1.first.click()
        page.wait_for_selector('[data-testid="products-compare-panel"]', timeout=10000)
        page.wait_for_timeout(250)
        compare_dims = page.locator('[data-testid^="compare-dim-"]').count()
        runner.record(
            "Sprint 3 Regression — ProductsPage 1v1 对比 tab",
            compare_dims >= 1,
            f"compareDims={compare_dims}",
        )

        # 2E. Sprint 3 Regression: Overview keyboard ArrowDown / ArrowRight + 5-role focus (品牌) + ! portal
        page.goto(f"{base_url}/#/workbench", wait_until="networkidle")
        page.wait_for_selector('[data-testid="dossier-title"]', timeout=15000)
        page.wait_for_timeout(350)

        # Click neutral background to ensure focus isn't inside an input
        page.locator('[data-testid="overview-verdict-title"]').click()
        title_before = page.locator('[data-testid="dossier-title"]').inner_text().strip()
        page.keyboard.press("ArrowDown")
        page.wait_for_timeout(250)
        title_after_down = page.locator('[data-testid="dossier-title"]').inner_text().strip()

        quote_before = page.locator('[data-testid="dossier-quote-well"]').inner_text().strip()
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(250)
        quote_after_right = page.locator('[data-testid="dossier-quote-well"]').inner_text().strip()

        # Switch role to 品牌
        role_sel = page.locator('[data-testid="overview-role-select"]')
        role_ok = False
        role_tag_text = ""
        if role_sel.count() > 0:
            select_sage_option(page, '[data-testid="overview-role-select"]', "品牌")
            page.wait_for_timeout(350)
            role_tag_text = page.locator('[data-testid="overview-role-focus-tag"]').inner_text().strip()
            role_ok = "品牌" in role_tag_text
            # Restore 老板视角 so state stays default
            select_sage_option(page, '[data-testid="overview-role-select"]', "老板")
            page.wait_for_timeout(250)

        ov_hint = page.locator('[data-testid^="metric-hint-"]').first
        ov_hint_res = verify_popover_in_viewport(page, ov_hint, vw, vh)

        runner.record(
            "Sprint 3 Regression — Overview ArrowDown/ArrowRight + 5-role (品牌) + ! portal",
            (title_after_down != title_before) and (quote_after_right != quote_before) and role_ok and ov_hint_res["ok"],
            f"arrowDown='{title_before[:12]}'->'{title_after_down[:12]}', arrowRightChanged={quote_after_right != quote_before}, roleTag='{role_tag_text}', hintOk={ov_hint_res['ok']}",
        )

        # 2F. Sprint 3 Regression: Reports ?view=present hides TopNav & TOC
        page.goto(f"{base_url}/#/reports?view=present", wait_until="networkidle")
        page.wait_for_selector('[data-testid="report-present-bar"]', timeout=15000)
        page.wait_for_timeout(250)
        present_check = page.evaluate(
            """() => {
                const topnavCount = document.querySelectorAll('.os-topnav').length;
                const tocVisible = Array.from(document.querySelectorAll('.os-reports-toc, .reports-sidebar, aside')).some(el => {
                    const st = getComputedStyle(el);
                    const r = el.getBoundingClientRect();
                    return st.display !== 'none' && st.visibility !== 'hidden' && r.width > 0 && r.height > 0;
                });
                const readerVisible = !!document.querySelector('[data-testid="report-present-reader"]');
                const exitVisible = !!document.querySelector('[data-testid="report-exit-present-btn"]');
                return { topnavCount, tocVisible, readerVisible, exitVisible };
            }"""
        )
        runner.record(
            "Sprint 3 Regression — Reports ?view=present hides TopNav & TOC",
            present_check["topnavCount"] == 0
            and not present_check["tocVisible"]
            and present_check["readerVisible"]
            and present_check["exitVisible"],
            json.dumps(present_check, ensure_ascii=False),
        )

        # 2G. Zero errors across entire interactive phase
        runner.record(
            "Interactive Suite — zero console/page/HTTP>=400 errors",
            len(console_errors) == 0 and len(page_errors) == 0 and len(http_errors) == 0,
            f"console={len(console_errors)}, page={len(page_errors)}, http={len(http_errors)}"
            + (f" | {console_errors[:2]} {page_errors[:2]} {http_errors[:2]}" if (console_errors or page_errors or http_errors) else ""),
        )

        ctx.close()
        browser.close()

    total = runner.passed + runner.failed
    print(f"\nFULL SUITE SUMMARY: {runner.passed}/{total} passed (failed={runner.failed})", flush=True)
    return 0 if runner.failed == 0 else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Sage Customer Voice Workbench consolidated regression suite")
    parser.add_argument("--base-url", default=DEFAULT_BASE, help="Target frontend URL (default: http://localhost:5179)")
    parser.add_argument("--shot-dir", default=str(DEFAULT_SHOT_DIR), help="Directory to save verification screenshots")
    args = parser.parse_args()
    sys.exit(run_suite(args.base_url.rstrip("/"), Path(args.shot_dir)))


if __name__ == "__main__":
    main()
