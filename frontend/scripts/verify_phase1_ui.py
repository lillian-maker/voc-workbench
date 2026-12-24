#!/usr/bin/env python3
"""
Phase 1 Automated Playwright UI & Computed-Style Hard Gate (10 Mandatory Assertions)
Evaluates http://localhost:5179/#/workbench across 800x800, 1280x800, and 1440x900
(plus 1024x800 KPI breakpoint & 760x800 TopNav resilience).
Exits non-zero if ANY assertion fails.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from playwright.sync_api import sync_playwright

DEFAULT_URL = "http://localhost:5179/#/workbench"


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Phase 1 UI design tokens, de-boxing, and responsive gates.")
    parser.add_argument("--url", default=DEFAULT_URL, help="Target Overview URL")
    parser.add_argument("--screenshots-dir", default="", help="Optional directory to save verification screenshots")
    args = parser.parse_args()

    os.environ["NO_PROXY"] = "*"
    os.environ["no_proxy"] = "*"

    if args.screenshots_dir:
        os.makedirs(args.screenshots_dir, exist_ok=True)

    console_errors: list[str] = []
    page_errors: list[str] = []
    all_failures: list[str] = []

    viewports = [(800, 800), (1280, 800), (1440, 900)]

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1440, "height": 900},
            timezone_id="Asia/Shanghai",
        )
        page = context.new_page()
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        # First measure 1024x800 KPI columns & 760x800 TopNav resilience for Assertion 3 & 9
        page.set_viewport_size({"width": 1024, "height": 800})
        page.goto(args.url, wait_until="networkidle")
        page.wait_for_selector(".kpi-pulse-grid", timeout=15000)
        page.wait_for_timeout(200)
        kpi_cols_1024 = page.evaluate(
            """() => {
                const grid = document.querySelector('.kpi-pulse-grid');
                return getComputedStyle(grid).gridTemplateColumns.trim().split(/\\s+/).length;
            }"""
        )

        page.set_viewport_size({"width": 760, "height": 800})
        page.wait_for_timeout(150)
        nav_760 = page.evaluate(
            """() => {
                const labels = ['总览', '商品', '查数', '效果回看', '报告'];
                return labels.map(lb => {
                    const btn = Array.from(document.querySelectorAll('.nav-item')).find(b => b.textContent.trim() === lb);
                    if (!btn) return { label: lb, ok: false };
                    const r = btn.getBoundingClientRect();
                    return {
                        label: lb,
                        left: Math.round(r.left),
                        right: Math.round(r.right),
                        height: Math.round(r.height),
                        ok: r.left >= 0 && r.right <= window.innerWidth && r.height <= 42
                    };
                });
            }"""
        )

        for w, h in viewports:
            print(f"\n============================================================")
            print(f" Phase 1 UI Gate @ Viewport {w}x{h} -> {args.url}")
            print(f"============================================================")
            page.set_viewport_size({"width": w, "height": h})
            page.goto(args.url, wait_until="networkidle")
            page.wait_for_selector(".kpi-pulse-grid", timeout=15000)
            page.wait_for_selector(".sage-finding-card", timeout=15000)
            page.wait_for_timeout(250)

            res = page.evaluate(
                """() => {
                    // 1. Zero native <select>
                    const nativeSelectCount = document.querySelectorAll('select').length;

                    // 2. Zero visible native checkbox
                    const checkboxes = Array.from(document.querySelectorAll("input[type='checkbox']")).map(cb => {
                        const r = cb.getBoundingClientRect();
                        return {
                            srOnly: cb.classList.contains('sr-only'),
                            width: Math.round(r.width * 100) / 100,
                            height: Math.round(r.height * 100) / 100
                        };
                    });
                    const customBoxes = Array.from(document.querySelectorAll('.sage-checkbox-box')).map(b => {
                        const cs = getComputedStyle(b);
                        const r = b.getBoundingClientRect();
                        return { w: Math.round(r.width), h: Math.round(r.height), radius: cs.borderRadius };
                    });

                    // 3. TopNav 5 nav items visible & single-line
                    const navLabels = ['总览', '商品', '查数', '效果回看', '报告'];
                    const navItems = navLabels.map(lb => {
                        const el = Array.from(document.querySelectorAll('.nav-item')).find(b => b.textContent.trim() === lb);
                        if (!el) return { label: lb, found: false, ok: false };
                        const r = el.getBoundingClientRect();
                        return {
                            label: lb,
                            found: true,
                            left: Math.round(r.left),
                            right: Math.round(r.right),
                            height: Math.round(r.height),
                            ok: r.left >= 0 && r.right <= window.innerWidth && r.height <= 42
                        };
                    });
                    const topNavHeight = getComputedStyle(document.querySelector('.top-nav')).height;

                    // 4. Zero horizontal overflow
                    const scrollWidth = document.documentElement.scrollWidth;
                    const innerWidth = window.innerWidth;

                    // 5. Badges 100% borderless
                    const badges = Array.from(document.querySelectorAll('.sage-badge, .badge, .metric-cmp-tag'));
                    const borderedBadges = badges
                        .filter(b => getComputedStyle(b).borderTopWidth !== '0px')
                        .map(b => ({ text: b.textContent.trim(), bw: getComputedStyle(b).borderTopWidth }));

                    // 6. Buttons 8px radius (0 pill buttons) & secondary buttons never use #B9C5D2
                    const targetBtnLabels = ['查数', '新增监测', '核验并交给专家 →', '查看交接进度 →'];
                    const keyButtons = targetBtnLabels.map(lb => {
                        const btn = Array.from(document.querySelectorAll('button')).find(
                            b => !b.classList.contains('nav-item') && b.textContent.trim() === lb
                        );
                        if (!btn) return { label: lb, found: false, borderRadius: null };
                        return { label: lb, found: true, borderRadius: getComputedStyle(btn).borderRadius };
                    });
                    const pillButtons = Array.from(document.querySelectorAll('button'))
                        .filter(b => parseFloat(getComputedStyle(b).borderTopLeftRadius || '0') >= 20)
                        .map(b => ({ text: b.textContent.trim(), r: getComputedStyle(b).borderTopLeftRadius }));
                    const secondaryBtns = Array.from(document.querySelectorAll('.sage-btn--secondary, .btn-secondary'));
                    const b9Secondary = secondaryBtns
                        .filter(b => getComputedStyle(b).borderTopColor === 'rgb(185, 197, 210)')
                        .map(b => b.textContent.trim());

                    // 7. Inline actions 100% borderless ([展开全文] & [立即更新（不扣费）])
                    const expandBtn = Array.from(document.querySelectorAll('button')).find(b => b.textContent.trim() === '展开全文');
                    const refreshBtn = Array.from(document.querySelectorAll('button')).find(b => b.textContent.trim() === '立即更新（不扣费）');
                    const inlineChecks = {
                        expandFound: Boolean(expandBtn),
                        expandBorderTop: expandBtn ? getComputedStyle(expandBtn).borderTopWidth : null,
                        expandBg: expandBtn ? getComputedStyle(expandBtn).backgroundColor : null,
                        refreshFound: Boolean(refreshBtn),
                        refreshBorderTop: refreshBtn ? getComputedStyle(refreshBtn).borderTopWidth : null,
                        refreshBg: refreshBtn ? getComputedStyle(refreshBtn).backgroundColor : null,
                    };

                    // 8. Risk card de-boxed & expert name un-truncated
                    const riskCards = Array.from(document.querySelectorAll('.sage-finding-card'));
                    const thickLeft = [];
                    const nestedMetricBoxes = [];
                    const horizontalDividers = [];
                    for (const card of riskCards) {
                        for (const el of Array.from(card.querySelectorAll('*'))) {
                            const cs = getComputedStyle(el);
                            if (parseFloat(cs.borderLeftWidth || '0') >= 3) {
                                thickLeft.push(el.className);
                            }
                            if (el.getAttribute('data-testid') === 'metric-compare') {
                                if (cs.borderTopWidth !== '0px' || cs.backgroundColor !== 'rgba(0, 0, 0, 0)') {
                                    nestedMetricBoxes.push({ bw: cs.borderTopWidth, bg: cs.backgroundColor });
                                }
                            }
                            if (el.tagName.toLowerCase() === 'hr') {
                                horizontalDividers.push('hr');
                            } else if (
                                el.tagName.toLowerCase() !== 'button' &&
                                (parseFloat(cs.borderTopWidth || '0') > 0 || parseFloat(cs.borderBottomWidth || '0') > 0)
                            ) {
                                horizontalDividers.push(`${el.tagName.toLowerCase()}.${el.className}`);
                            }
                        }
                    }
                    const quoteCard = document.querySelector('.finding-card-quote');
                    const quoteCs = quoteCard ? getComputedStyle(quoteCard) : null;
                    const expertEls = Array.from(document.querySelectorAll('.finding-card-expert')).filter(e =>
                        e.textContent.includes('产品安全与客诉响应专家')
                    );
                    const expertChecks = expertEls.map(e => ({
                        text: e.textContent.trim(),
                        scrollWidth: e.scrollWidth,
                        clientWidth: e.clientWidth,
                        clipped: e.scrollWidth > e.clientWidth + 1 || e.textContent.includes('...')
                    }));

                    // 9. KPI grid columns
                    const kpiGrid = document.querySelector('.kpi-pulse-grid');
                    const kpiCols = getComputedStyle(kpiGrid).gridTemplateColumns.trim().split(/\\s+/).length;

                    return {
                        nativeSelectCount,
                        checkboxes,
                        customBoxes,
                        topNavHeight,
                        navItems,
                        scrollWidth,
                        innerWidth,
                        badgeCount: badges.length,
                        borderedBadges,
                        keyButtons,
                        secondaryCount: secondaryBtns.length,
                        b9Secondary,
                        pillButtons,
                        inlineChecks,
                        debox: {
                            cardCount: riskCards.length,
                            thickLeft,
                            nestedMetricBoxes,
                            horizontalDividers,
                            quoteBorderTop: quoteCs ? quoteCs.borderTopWidth : null,
                            quoteBg: quoteCs ? quoteCs.backgroundColor : null,
                            expertChecks
                        },
                        kpiCols
                    };
                }"""
            )

            def record(num: int, title: str, ok: bool, detail: str) -> None:
                tag = "PASS" if ok else "FAIL"
                print(f"  [{tag}] #{num:02d} {title} :: {detail}")
                if not ok:
                    all_failures.append(f"[{w}x{h}] #{num:02d} {title} :: {detail}")

            record(
                1,
                "零原生下拉 (select === 0)",
                res["nativeSelectCount"] == 0,
                f"selectCount={res['nativeSelectCount']}",
            )
            record(
                2,
                "零可见原生复选框 (SageCheckbox sr-only <=1px + 16x16 5px 视觉框)",
                len(res["checkboxes"]) >= 1
                and all(cb["srOnly"] and cb["width"] <= 1 and cb["height"] <= 1 for cb in res["checkboxes"])
                and len(res["customBoxes"]) >= 1
                and all(b["w"] == 16 and b["h"] == 16 and b["radius"] == "5px" for b in res["customBoxes"]),
                json.dumps({"inputs": res["checkboxes"], "boxes": res["customBoxes"]}, ensure_ascii=False),
            )
            record(
                3,
                "顶栏 5 导航全宽可见不丢项 (含 760px 下界实测)",
                res["topNavHeight"] == "56px"
                and all(it["ok"] for it in res["navItems"])
                and all(it["ok"] for it in nav_760),
                json.dumps({"navHeight": res["topNavHeight"], "items": res["navItems"]}, ensure_ascii=False),
            )
            record(
                4,
                "零水平溢出 (scrollWidth <= innerWidth)",
                res["scrollWidth"] <= res["innerWidth"],
                f"scrollWidth={res['scrollWidth']}, innerWidth={res['innerWidth']}",
            )
            record(
                5,
                "徽标 100% 无边框 (borderTopWidth === '0px')",
                res["badgeCount"] > 0 and len(res["borderedBadges"]) == 0,
                f"checked={res['badgeCount']} badges, bordered={res['borderedBadges']}",
            )
            record(
                6,
                "按钮零圆药丸 (8px) + Secondary 彻底回收 #B9C5D2",
                all(b["found"] and b["borderRadius"] == "8px" for b in res["keyButtons"])
                and len(res["pillButtons"]) == 0
                and res["secondaryCount"] > 0
                and len(res["b9Secondary"]) == 0,
                json.dumps(
                    {
                        "keyButtons": res["keyButtons"],
                        "pillButtons": res["pillButtons"],
                        "secondaryChecked": res["secondaryCount"],
                        "b9Secondary": res["b9Secondary"],
                    },
                    ensure_ascii=False,
                ),
            )
            record(
                7,
                "内联动作 100% 无边框 ([展开全文] & [立即更新（不扣费）])",
                res["inlineChecks"]["expandFound"]
                and res["inlineChecks"]["expandBorderTop"] == "0px"
                and res["inlineChecks"]["expandBg"] == "rgba(0, 0, 0, 0)"
                and res["inlineChecks"]["refreshFound"]
                and res["inlineChecks"]["refreshBorderTop"] == "0px"
                and res["inlineChecks"]["refreshBg"] == "rgba(0, 0, 0, 0)",
                json.dumps(res["inlineChecks"], ensure_ascii=False),
            )
            record(
                8,
                "风险卡彻底去框且不截断专家名",
                res["debox"]["cardCount"] > 0
                and len(res["debox"]["thickLeft"]) == 0
                and len(res["debox"]["nestedMetricBoxes"]) == 0
                and len(res["debox"]["horizontalDividers"]) == 0
                and res["debox"]["quoteBorderTop"] == "0px"
                and res["debox"]["quoteBg"] == "rgb(247, 249, 252)"
                and len(res["debox"]["expertChecks"]) > 0
                and all(
                    not e["clipped"] and "专家" in e["text"]
                    for e in res["debox"]["expertChecks"]
                ),
                json.dumps(res["debox"], ensure_ascii=False),
            )

            expected_cols = 2 if w < 1024 else 4
            record(
                9,
                f"KPI 断点精准生效 ({w}px -> {expected_cols} 列, 1024px -> 4 列)",
                res["kpiCols"] == expected_cols and kpi_cols_1024 == 4,
                f"cols@{w}px={res['kpiCols']}, cols@1024px={kpi_cols_1024}",
            )

            # 10. Interactive & 5-role verification + Boss core data & local timestamp zero regression
            main_text_boss = page.locator("main").inner_text()
            eff_text_boss = page.locator("section[aria-label='口碑效果回看']").inner_text()
            boss_data_ok = (
                "4.21★" in main_text_boss
                and "3 项" in main_text_boss
                and "+49.9" in main_text_boss
                and "20:41" in eff_text_boss
            )

            # Test SageSelect listbox open -> select option -> reset
            win_trigger = page.get_by_role("button", name="按时间窗筛选")
            win_trigger.click()
            listbox = page.get_by_role("listbox", name="按时间窗筛选")
            listbox.wait_for(timeout=3000)
            listbox_open_ok = listbox.count() == 1
            page.get_by_role("option", name="近 90 天").click()
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(150)
            switched_to_90 = "近 90 天" in win_trigger.inner_text()
            win_trigger.click()
            page.get_by_role("option", name="全部时间").click()
            page.wait_for_load_state("networkidle")
            page.wait_for_selector(".sage-finding-card", timeout=10000)
            page.wait_for_timeout(150)
            restored_all = "全部时间" in win_trigger.inner_text()

            # Cycle all 5 roles
            roles_ok = True
            role_details = []
            for role_name in ["老板", "产品", "品牌", "运营", "客服"]:
                role_btn = page.locator("[data-testid='global-role-switcher'] button", has_text=role_name)
                role_btn.click()
                page.wait_for_timeout(150)
                r_check = page.evaluate(
                    """(expectedRole) => {
                        const grid = document.querySelector('.kpi-pulse-grid');
                        const cards = document.querySelectorAll('.sage-finding-card').length;
                        const overflow = document.documentElement.scrollWidth <= window.innerWidth;
                        const selects = document.querySelectorAll('select').length;
                        return {
                            gridRole: grid ? grid.getAttribute('data-role') : null,
                            cards,
                            overflow,
                            selects,
                            ok: Boolean(grid && grid.getAttribute('data-role') === expectedRole && cards >= 1 && overflow && selects === 0)
                        };
                    }""",
                    role_name,
                )
                role_details.append(f"{role_name}:cards={r_check['cards']}")
                if not r_check["ok"]:
                    roles_ok = False
                if args.screenshots_dir and w == 1440 and role_name != "老板":
                    page.screenshot(path=os.path.join(args.screenshots_dir, f"role_{role_name}_{w}x{h}.png"))

            # Return to Boss role for viewport screenshot
            page.locator("[data-testid='global-role-switcher'] button", has_text="老板").click()
            page.wait_for_timeout(150)
            if args.screenshots_dir:
                page.screenshot(path=os.path.join(args.screenshots_dir, f"overview_boss_{w}x{h}.png"))

            inter_ok = (
                boss_data_ok
                and listbox_open_ok
                and switched_to_90
                and restored_all
                and roles_ok
                and len(console_errors) == 0
                and len(page_errors) == 0
            )
            record(
                10,
                "交互与逻辑零回退 (SageSelect listbox + 5 角色切换 + 老板核心指标与 20:41 本地时间 + 0 报错)",
                inter_ok,
                f"bossMetrics={boss_data_ok}, listbox={listbox_open_ok}/{switched_to_90}/{restored_all}, roles=[{', '.join(role_details)}], consoleErrors={len(console_errors)}, pageErrors={len(page_errors)}",
            )

        browser.close()

    print("\n============================================================")
    if all_failures:
        print(f"PHASE 1 UI GATE FAILED ({len(all_failures)} failure(s)):")
        for f in all_failures:
            print(f"  - {f}")
        return 1

    print("PHASE 1 UI GATE PASSED: 10/10 assertions green across 800x800, 1280x800, and 1440x900!")
    print("============================================================")
    return 0


if __name__ == "__main__":
    sys.exit(main())
