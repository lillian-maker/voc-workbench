#!/usr/bin/env python3
"""
Steel & Porcelain + C-Position TopNav Full-Site Playwright Hard Gate (17 Mandatory Assertions).
Strictly READ-ONLY against live real DB at http://localhost:5179:
  - Never clicks 确认交给专家, L1-L4 switches, 立即更新（不扣费）, upload, or disconnect buttons.
  - Uses timezone_id="Asia/Shanghai".
  - Runs across 1280x800, 1440x900, and 800x800.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from playwright.sync_api import Browser, Page, sync_playwright

DEFAULT_BASE = "http://localhost:5179"
NAV_ITEMS = ["总览", "商品", "查数", "效果回看", "报告"]
ROLES = ["老板", "产品", "品牌", "运营", "客服"]
DETAIL_TABS = ["健康与问题诊断", "卖点与竞品对比", "原话明细库", "口碑与履约"]
INTERNAL_CODE_RE = re.compile(r"\bD\d{2}\b|AGT-|MCP|SSOT|DIH|slot 0")
ODOR_KEYWORD_RE = re.compile(r"异味|气味|怪味|味道|臭|烧焦|化学|刺鼻")


def wait_settled(page: Page, ms: int = 450) -> None:
    try:
        page.wait_for_load_state("networkidle", timeout=8000)
    except Exception:
        pass
    page.wait_for_timeout(ms)


def save_shot(page: Page, shots_dir: Optional[Path], name: str, full_page: bool = False) -> None:
    if not shots_dir:
        return
    shots_dir.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(shots_dir / f"{name}.png"), full_page=full_page)


def check_no_native_forms(page: Page) -> Dict[str, Any]:
    return page.evaluate(
        """() => {
            const selects = document.querySelectorAll('select').length;
            const visibleCheckboxes = [];
            for (const el of document.querySelectorAll('input[type="checkbox"]')) {
                const st = getComputedStyle(el);
                const r = el.getBoundingClientRect();
                const isSrOnly = el.classList.contains('sr-only') || el.classList.contains('sage-checkbox-input');
                if (!isSrOnly && r.width >= 4 && r.height >= 4 && parseFloat(st.opacity || '1') > 0 && st.visibility !== 'hidden') {
                    visibleCheckboxes.push(el.getAttribute('aria-label') || el.id || 'unnamed');
                }
            }
            return { selects, visibleCheckboxes };
        }"""
    )


def check_no_bold_700(page: Page) -> List[Dict[str, Any]]:
    return page.evaluate(
        """() => {
            const bad = [];
            const sel = 'h1,h2,h3,h4,strong,b,th,button,span,div,p,td,a,label';
            for (const el of document.querySelectorAll(sel)) {
                const r = el.getBoundingClientRect();
                if (r.width === 0 || r.height === 0) continue;
                let hasDirectText = false;
                for (const n of el.childNodes) {
                    if (n.nodeType === 3 && n.textContent && n.textContent.trim().length > 0) {
                        hasDirectText = true;
                        break;
                    }
                }
                if (!hasDirectText) continue;
                const st = getComputedStyle(el);
                if (st.visibility === 'hidden' || st.display === 'none' || parseFloat(st.opacity || '1') === 0) continue;
                const w = parseInt(st.fontWeight, 10);
                if (!Number.isNaN(w) && w >= 700) {
                    bad.push({
                        tag: el.tagName,
                        cls: String(el.className || '').slice(0, 40),
                        text: el.textContent.trim().slice(0, 24),
                        weight: st.fontWeight,
                    });
                    if (bad.length >= 15) break;
                }
            }
            return bad;
        }"""
    )


def check_no_pure_black_or_gradient(page: Page) -> Dict[str, Any]:
    return page.evaluate(
        """() => {
            const pureBlack = [];
            const gradients = [];
            for (const el of document.querySelectorAll('body *')) {
                const tag = el.tagName;
                if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'NOSCRIPT') continue;
                const r = el.getBoundingClientRect();
                if (r.width === 0 || r.height === 0) continue;
                const st = getComputedStyle(el);
                if (st.visibility === 'hidden' || st.display === 'none') continue;
                let hasDirectText = false;
                for (const n of el.childNodes) {
                    if (n.nodeType === 3 && n.textContent && n.textContent.trim().length > 0) {
                        hasDirectText = true;
                        break;
                    }
                }
                if (hasDirectText && st.color === 'rgb(0, 0, 0)') {
                    pureBlack.push({ kind: 'color', tag, text: el.textContent.trim().slice(0, 20) });
                }
                if (st.backgroundColor === 'rgb(0, 0, 0)') {
                    pureBlack.push({ kind: 'bg', tag, cls: String(el.className || '').slice(0, 30) });
                }
                if (st.backgroundImage && st.backgroundImage.includes('gradient')) {
                    gradients.push({ tag, cls: String(el.className || '').slice(0, 30), img: st.backgroundImage.slice(0, 60) });
                }
                if (pureBlack.length >= 10 && gradients.length >= 10) break;
            }
            return { pureBlack, gradients };
        }"""
    )


def check_topnav_tabs(page: Page) -> Dict[str, Any]:
    return page.evaluate(
        """(expected) => {
            const vw = window.innerWidth;
            const nav = document.querySelector('.top-nav');
            const tabs = Array.from(document.querySelectorAll('.top-nav-tab')).filter(el => {
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0;
            });
            const labels = tabs.map(t => t.textContent?.trim());
            const rects = tabs.map(t => {
                const r = t.getBoundingClientRect();
                return { label: t.textContent?.trim(), left: r.left, right: r.right, top: r.top, bottom: r.bottom };
            });
            const tops = rects.map(r => Math.round(r.top));
            const topSpread = tops.length ? Math.max(...tops) - Math.min(...tops) : 0;
            const allInRow1 = rects.every(r => r.top >= -0.5 && r.bottom <= 56.5);
            const clipped = rects.filter(r => r.left < -0.5 || r.right > vw + 0.5);
            const missing = expected.filter(x => !labels.includes(x));
            const overflow = document.documentElement.scrollWidth > vw + 1;
            const navOverflow = nav ? nav.scrollWidth > nav.clientWidth + 1 : false;
            const activeTab = document.querySelector('.top-nav-tab.is-active');
            const activeStyle = activeTab ? {
                label: activeTab.textContent?.trim(),
                bg: getComputedStyle(activeTab).backgroundColor,
                color: getComputedStyle(activeTab).color,
                weight: parseInt(getComputedStyle(activeTab).fontWeight, 10),
            } : null;
            return { vw, labels, missing, clipped, topSpread, allInRow1, overflow, navOverflow, activeStyle };
        }""",
        NAV_ITEMS,
    )


def record(results: List[Dict[str, Any]], idx: int, name: str, ok: bool, detail: str) -> None:
    tag = "PASS" if ok else "FAIL"
    print(f"[{tag}] #{idx:02d} {name} — {detail}")
    results.append({"id": idx, "name": name, "ok": ok, "detail": detail})


def attach_error_listeners(page: Page, console_errors: List[str], page_errors: List[str]) -> None:
    page.on(
        "console",
        lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
    )
    page.on("pageerror", lambda err: page_errors.append(str(err)))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=DEFAULT_BASE)
    parser.add_argument("--screenshots-dir", default="")
    args = parser.parse_args()

    base = args.base_url.rstrip("/")
    shots_dir = Path(args.screenshots_dir) if args.screenshots_dir else None

    results: List[Dict[str, Any]] = []
    console_errors: List[str] = []
    page_errors: List[str] = []

    native_issues: List[str] = []
    bold_issues: List[str] = []
    color_issues: List[str] = []
    overflow_issues: List[str] = []

    def audit_current_view(page: Page, label: str, check_overflow: bool = True) -> None:
        nf = check_no_native_forms(page)
        if nf["selects"] > 0 or nf["visibleCheckboxes"]:
            native_issues.append(f"{label}: selects={nf['selects']}, checkboxes={nf['visibleCheckboxes']}")
        b700 = check_no_bold_700(page)
        if b700:
            bold_issues.append(f"{label}: {b700[:3]}")
        cg = check_no_pure_black_or_gradient(page)
        if cg["pureBlack"] or cg["gradients"]:
            color_issues.append(f"{label}: black={cg['pureBlack'][:2]} grad={cg['gradients'][:2]}")
        if check_overflow:
            sw = page.evaluate("() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth })")
            if sw["sw"] > sw["iw"] + 1:
                overflow_issues.append(f"{label}: scrollWidth={sw['sw']} > innerWidth={sw['iw']}")

    with sync_playwright() as p:
        browser: Browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            timezone_id="Asia/Shanghai",
            locale="zh-CN",
        )
        page = context.new_page()
        attach_error_listeners(page, console_errors, page_errors)

        # ---- Load Overview at 1280x800 ----
        page.goto(f"{base}/#/workbench", wait_until="domcontentloaded")
        page.wait_for_selector('[data-testid="overview-cockpit"]', timeout=15000)
        wait_settled(page, 600)
        save_shot(page, shots_dir, "01_overview_1280x800")

        audit_current_view(page, "overview@1280")

        # #02 Anchor weights (KPI === 600, Side-Peek title === 600, active nav === 600)
        anchor_weights = page.evaluate(
            """() => ({
                kpis: Array.from(document.querySelectorAll('.cockpit-kpi-val')).map(el => parseInt(getComputedStyle(el).fontWeight, 10)),
                sidePeekTitle: (() => {
                    const el = document.querySelector('.side-peek-title');
                    return el ? parseInt(getComputedStyle(el).fontWeight, 10) : null;
                })(),
                activeNav: (() => {
                    const el = document.querySelector('.top-nav-tab.is-active');
                    return el ? parseInt(getComputedStyle(el).fontWeight, 10) : null;
                })(),
            })"""
        )

        # #03 P0 brick-red strictly rgb(141, 57, 55) (#8D3937)
        p0_colors = page.evaluate(
            """() => {
                const riskKpi = document.querySelector('.cockpit-kpi-val.is-risk');
                const riskBadge = document.querySelector('.cockpit-queue-row .sage-badge--risk');
                return {
                    kpiColor: riskKpi ? getComputedStyle(riskKpi).color : null,
                    badgeColor: riskBadge ? getComputedStyle(riskBadge).color : null,
                };
            }"""
        )

        # #04 Borderless sub-controls & Stitch snapped radii
        debox_check = page.evaluate(
            """() => {
                const checkEl = (sel, expectRadius, label) => {
                    const el = document.querySelector(sel);
                    if (!el) return { label, missing: true };
                    const st = getComputedStyle(el);
                    return {
                        label,
                        bt: st.borderTopWidth,
                        radius: st.borderTopLeftRadius,
                        expectRadius,
                    };
                };
                const items = [
                    checkEl('[data-testid="topnav-role-select"]', '8px', 'topnav-role-select'),
                    checkEl('[data-testid="topnav-time-select"]', '8px', 'topnav-time-select'),
                    checkEl('[data-testid="topnav-filter-btn"]', '8px', 'topnav-filter-btn'),
                    checkEl('[data-testid="topnav-cmdk-btn"]', '8px', 'topnav-cmdk-btn'),
                    checkEl('[data-testid="topnav-sources-btn"]', '8px', 'topnav-sources-btn'),
                    checkEl('[data-testid="topnav-expert-btn"]', '8px', 'topnav-expert-btn'),
                    checkEl('[data-testid="topnav-add-btn"]', '8px', 'topnav-add-btn'),
                    checkEl('[data-testid="cockpit-ai-focus"]', '12px', 'cockpit-ai-focus'),
                    checkEl('[data-testid="side-peek-callout"]', '12px', 'side-peek-callout'),
                    checkEl('[data-testid="side-peek-all-quotes-btn"]', '8px', 'side-peek-all-quotes-btn'),
                    checkEl('[data-testid="side-peek-expand-btn"]', '6px', 'side-peek-expand-btn'),
                    checkEl('[data-testid="side-peek-more-btn"]', '6px', 'side-peek-more-btn'),
                    checkEl('[data-testid="side-peek-close-btn"]', '6px', 'side-peek-close-btn'),
                    checkEl('[data-testid="cockpit-kpi-card"]', '16px', 'cockpit-kpi-card'),
                    checkEl('[data-testid="cockpit-queue-card"]', '16px', 'cockpit-queue-card'),
                    checkEl('[data-testid="cockpit-opp-block"]', '16px', 'cockpit-opp-block'),
                    checkEl('[data-testid="cockpit-actions-block"]', '16px', 'cockpit-actions-block'),
                    checkEl('[data-testid="overview-side-peek"]', '16px', 'overview-side-peek'),
                ];
                // Sub-controls must have borderTopWidth === 0px (Porcelain cards keep 1px hairline)
                const mustBeBorderless = new Set([
                    'topnav-role-select', 'topnav-time-select', 'topnav-filter-btn',
                    'topnav-cmdk-btn', 'topnav-sources-btn', 'topnav-expert-btn',
                    'topnav-add-btn', 'cockpit-ai-focus', 'side-peek-callout',
                    'side-peek-all-quotes-btn', 'side-peek-expand-btn',
                    'side-peek-more-btn', 'side-peek-close-btn',
                ]);
                const badgesBad = [];
                for (const b of document.querySelectorAll('.sage-badge, .side-peek-tag-chip')) {
                    const st = getComputedStyle(b);
                    if (st.borderTopWidth !== '0px' || st.borderTopLeftRadius !== '6px') {
                        badgesBad.push({ text: b.textContent?.trim(), bt: st.borderTopWidth, r: st.borderTopLeftRadius });
                    }
                }
                const nav = document.querySelector('.top-nav');
                return {
                    items: items.map(it => ({ ...it, checkBorderless: mustBeBorderless.has(it.label) })),
                    navHeight: nav ? Math.round(nav.getBoundingClientRect().height) : null,
                    navBb: nav ? getComputedStyle(nav).borderBottomWidth : null,
                    badgesBad,
                };
            }"""
        )

        # #05 Pure icon buttons & Side-Peek collapse/restore
        peek_icons = page.evaluate(
            """() => {
                const topbar = document.querySelector('[data-testid="side-peek-topbar"]');
                const heading = topbar?.querySelector('.side-peek-heading')?.textContent?.trim() || '';
                const topbarText = topbar?.textContent?.trim() || '';
                const btns = Array.from(topbar?.querySelectorAll('.sage-icon-btn') || []).map(b => {
                    const r = b.getBoundingClientRect();
                    const st = getComputedStyle(b);
                    return {
                        aria: b.getAttribute('aria-label'),
                        w: Math.round(r.width),
                        h: Math.round(r.height),
                        bt: st.borderTopWidth,
                        txt: b.textContent?.trim() || '',
                    };
                });
                return { heading, topbarText, btns };
            }"""
        )

        # #09 Quote line-height & full-width callout
        quote_metrics = page.evaluate(
            """() => {
                const q = document.querySelector('[data-testid="side-peek-quote"]');
                const callout = document.querySelector('[data-testid="side-peek-callout"]');
                const body = document.querySelector('.side-peek-body');
                if (!q || !callout || !body) return null;
                const qs = getComputedStyle(q);
                const bs = getComputedStyle(body);
                const fs = parseFloat(qs.fontSize);
                const lh = parseFloat(qs.lineHeight);
                const bodyInnerW = body.clientWidth - parseFloat(bs.paddingLeft) - parseFloat(bs.paddingRight);
                return {
                    fontSize: fs,
                    lineHeight: lh,
                    ratio: +(lh / fs).toFixed(2),
                    calloutWidth: callout.getBoundingClientRect().width,
                    bodyInnerW,
                };
            }"""
        )

        # #07 1280x800 zero-scroll cockpit fit
        fit_1280 = page.evaluate(
            """() => {
                const vh = window.innerHeight;
                const vw = window.innerWidth;
                const checkRect = (el, label) => {
                    if (!el) return { label, missing: true };
                    const r = el.getBoundingClientRect();
                    return { label, top: Math.round(r.top), bottom: Math.round(r.bottom), ok: r.top >= -1 && r.bottom <= vh + 1 };
                };
                const rows = Array.from(document.querySelectorAll('[data-testid="cockpit-queue-row"]'));
                const items = [
                    checkRect(document.querySelector('[data-testid="overview-cmd-bar"]'), 'cmd-bar'),
                    checkRect(document.querySelector('[data-testid="cockpit-kpi-card"]'), 'kpi-card'),
                    checkRect(document.querySelector('[data-testid="cockpit-queue-card"]'), 'queue-card'),
                    checkRect(document.querySelector('[data-testid="cockpit-opp-block"]'), 'opp-block'),
                    checkRect(document.querySelector('[data-testid="cockpit-actions-block"]'), 'actions-block'),
                    checkRect(document.querySelector('.side-peek-actions'), 'side-peek-actions'),
                ];
                return {
                    vw,
                    vh,
                    scrollHeight: document.documentElement.scrollHeight,
                    scrollWidth: document.documentElement.scrollWidth,
                    rowCount: rows.length,
                    failed: items.filter(x => x.missing || !x.ok),
                };
            }"""
        )

        # #14 Steel & Porcelain material verification on Overview
        porcelain_ov = page.evaluate(
            """() => {
                const shell = document.querySelector('.app-shell');
                const bodyBg = getComputedStyle(document.body).backgroundColor;
                const shellBg = shell ? getComputedStyle(shell).backgroundColor : null;
                const cards = [
                    '[data-testid="cockpit-kpi-card"]',
                    '[data-testid="cockpit-queue-card"]',
                    '[data-testid="cockpit-opp-block"]',
                    '[data-testid="cockpit-actions-block"]',
                    '[data-testid="overview-side-peek"]',
                ].map(sel => {
                    const el = document.querySelector(sel);
                    if (!el) return { sel, missing: true };
                    const st = getComputedStyle(el);
                    return { sel, bg: st.backgroundColor, shadow: st.boxShadow, borderTop: st.borderTopWidth };
                });
                const callout = document.querySelector('[data-testid="side-peek-callout"]');
                const calloutBg = callout ? getComputedStyle(callout).backgroundColor : null;
                return { bodyBg, shellBg, cards, calloutBg };
            }"""
        )

        # #15 Zero accidental truncation at 1280x800
        trunc_check = page.evaluate(
            """() => {
                const subs = Array.from(document.querySelectorAll('.cockpit-kpi-sub')).map(el => ({
                    text: el.textContent?.trim() || '',
                    sw: el.scrollWidth,
                    cw: el.clientWidth,
                    ok: el.scrollWidth <= el.clientWidth + 1,
                }));
                const actionCard = document.querySelector('[data-testid="cockpit-actions-block"]');
                const line1 = actionCard?.querySelector('.cockpit-action-line1');
                const line2 = actionCard?.querySelector('.cockpit-action-line2');
                const actionText = actionCard?.textContent?.trim() || '';
                return {
                    subs,
                    actionText,
                    line1Ok: line1 ? line1.scrollWidth <= line1.clientWidth + 1 : false,
                    line1Text: line1?.textContent?.trim() || '',
                    line2Ok: line2 ? line2.scrollWidth <= line2.clientWidth + 1 : false,
                };
            }"""
        )

        # #16 Zero orphan wrap on Side-Peek delta badge (+0.5pp 较差)
        delta_badge_info = page.evaluate(
            """() => {
                const el = document.querySelector('[data-testid="side-peek-delta-badge"]');
                if (!el) return null;
                const r = el.getBoundingClientRect();
                return { text: el.textContent?.trim() || '', height: Math.round(r.height), width: Math.round(r.width) };
            }"""
        )

        # #17 4-step progress track dot/label center alignment & hollow upcoming circle
        track_check = page.evaluate(
            """() => {
                const steps = Array.from(document.querySelectorAll('[data-testid="side-peek-progress"] .side-peek-step'));
                const details = steps.map(s => {
                    const dot = s.querySelector('.side-peek-track-dot');
                    const lbl = s.querySelector('.side-peek-track-label');
                    const dr = dot.getBoundingClientRect();
                    const lr = lbl.getBoundingClientRect();
                    const st = getComputedStyle(dot);
                    return {
                        label: lbl.textContent?.trim(),
                        cls: s.className,
                        diff: +Math.abs((dr.left + dr.width / 2) - (lr.left + lr.width / 2)).toFixed(2),
                        dotBg: st.backgroundColor,
                        dotBorder: st.borderTopWidth,
                    };
                });
                return details;
            }"""
        )

        # #10 2 Data Micro-Defects (P0 #1 odor quote & P0 #2 -0.9pp)
        p0_1_row = page.locator('[data-testid="cockpit-queue-row"][data-theme-id="THM-PQ-03"]').first
        p0_1_quote = ""
        if p0_1_row.count() > 0:
            p0_1_row.click()
            page.wait_for_timeout(200)
            p0_1_quote = page.locator('[data-testid="side-peek-quote"]').text_content() or ""

        p0_2_row = page.locator('[data-testid="cockpit-queue-row"][data-theme-id="THM-PQ-01"]').first
        p0_2_row_text = ""
        p0_2_peek_text = ""
        if p0_2_row.count() > 0:
            p0_2_row_text = p0_2_row.text_content() or ""
            p0_2_row.click()
            page.wait_for_timeout(200)
            p0_2_peek_text = page.locator('[data-testid="overview-side-peek"]').text_content() or ""
            p0_1_row.click()
            page.wait_for_timeout(150)

        # Overview M1+M2 baseline text
        ov_text = page.locator("body").text_content() or ""
        ov_baseline_ok = all(tok in ov_text for tok in ["4.21", "3", "+49.9", "20:41"])

        # Side-Peek collapse & restore (#05)
        page.locator('[data-testid="side-peek-close-btn"]').click()
        page.wait_for_timeout(200)
        collapsed_ok = page.locator('[data-testid="overview-side-peek"]').count() == 0
        left_full_cls = "is-full-left" in (page.locator('[data-testid="overview-cockpit"]').get_attribute("class") or "")
        page.locator('[data-testid="cockpit-queue-row"]').first.click()
        page.wait_for_timeout(200)
        restored_ok = page.locator('[data-testid="overview-side-peek"]').count() == 1

        # TopNav 1280 check
        nav_1280 = check_topnav_tabs(page)

        # Cmd+K, Filter popover, Sources popover
        page.locator('[data-testid="topnav-cmdk-btn"]').click()
        page.wait_for_selector('[data-testid="cmdk-modal"]', timeout=5000)
        wait_settled(page, 200)
        audit_current_view(page, "cmdk-modal")
        page.locator('[data-testid="cmdk-close-btn"]').click()
        page.wait_for_timeout(150)

        page.locator('[data-testid="topnav-filter-btn"]').click()
        page.wait_for_selector('[data-testid="topnav-filter-popover"]', timeout=5000)
        wait_settled(page, 150)
        audit_current_view(page, "filter-popover")
        page.keyboard.press("Escape")
        page.wait_for_timeout(150)

        page.locator('[data-testid="topnav-sources-btn"]').click()
        page.wait_for_selector('[data-testid="topnav-sources-popover"]', timeout=5000)
        wait_settled(page, 150)
        audit_current_view(page, "sources-popover")
        page.keyboard.press("Escape")
        page.wait_for_timeout(150)

        # Unified FindingDrawer & all 3 tabs
        page.locator('[data-testid="side-peek-expand-btn"]').click()
        page.wait_for_selector('[role="dialog"]', timeout=5000)
        wait_settled(page, 350)
        save_shot(page, shots_dir, "08_finding_drawer")
        audit_current_view(page, "drawer-summary")
        for tab_btn_txt in ["原话明细", "交给专家"]:
            tbtn = page.locator('[role="dialog"] button', has_text=tab_btn_txt).first
            if tbtn.count() > 0:
                tbtn.click()
                page.wait_for_timeout(250)
                audit_current_view(page, f"drawer-{tab_btn_txt}")
        page.locator('[role="dialog"] .sage-icon-btn').first.click()
        page.wait_for_timeout(200)

        # Sage App Expert modal
        page.locator('[data-testid="topnav-expert-btn"]').click()
        page.wait_for_selector('[role="dialog"]', timeout=5000)
        wait_settled(page, 300)
        expert_text = page.locator('[role="dialog"]').text_content() or ""
        expert_ok = all(tok in expert_text for tok in ["L1", "L2", "L3", "L4", "物理禁区"])
        save_shot(page, shots_dir, "09_expert_modal")
        audit_current_view(page, "expert-modal")
        page.locator('[role="dialog"] .sage-icon-btn').first.click()
        page.wait_for_timeout(200)

        # #06 part A: boss switches all 5 roles
        role_switch_ok = True
        role_switch_detail: List[str] = []
        for rname in ROLES:
            trigger = page.locator('[data-testid="topnav-role-select"]')
            trigger.click()
            page.wait_for_timeout(120)
            opt = page.locator('[role="option"]', has_text=rname).first
            if opt.count() == 0:
                role_switch_ok = False
                role_switch_detail.append(f"missing:{rname}")
                break
            opt.click()
            page.wait_for_timeout(250)
            role_switch_detail.append(rname)
        if role_switch_ok:
            page.locator('[data-testid="topnav-role-select"]').click()
            page.wait_for_timeout(100)
            page.locator('[role="option"]', has_text="老板").first.click()
            page.wait_for_timeout(250)

        # ---- 1440x900 Overview ----
        page.set_viewport_size({"width": 1440, "height": 900})
        wait_settled(page, 350)
        nav_1440 = check_topnav_tabs(page)
        fit_1440 = page.evaluate(
            "() => ({ sh: document.documentElement.scrollHeight, vh: window.innerHeight, sw: document.documentElement.scrollWidth, iw: window.innerWidth })"
        )
        save_shot(page, shots_dir, "02_overview_1440x900")

        # ---- 800x800 Overview ----
        page.set_viewport_size({"width": 800, "height": 800})
        wait_settled(page, 350)
        nav_800 = check_topnav_tabs(page)
        save_shot(page, shots_dir, "03_overview_800x800")

        # Restore 1280x800 for remaining 5 pages
        page.set_viewport_size({"width": 1280, "height": 800})
        wait_settled(page, 250)

        # ---- Products (#/products) ----
        page.goto(f"{base}/#/products", wait_until="domcontentloaded")
        page.wait_for_selector('button:has-text("进入本品诊断")', timeout=15000)
        wait_settled(page, 350)
        audit_current_view(page, "products")
        prod_text = page.locator("body").text_content() or ""
        prod_ok = all(tok in prod_text for tok in ["858", "49.5%", "38.5%", "12%"])
        save_shot(page, shots_dir, "04_products_1280x800")

        own_btn = page.locator("button", has_text="进入本品诊断").first
        tab1_ok = False
        if own_btn.count() > 0:
            own_btn.click()
            page.wait_for_selector('.tab-btn:has-text("健康与问题诊断")', timeout=15000)
            wait_settled(page, 600)
            audit_current_view(page, "product-detail-tab1")
            tab1_txt = page.locator("body").text_content() or ""
            tab1_ok = ("13/858" in tab1_txt) or ("13 / 858" in tab1_txt)
            save_shot(page, shots_dir, "04b_product_detail_tab1")
            for tab_name in DETAIL_TABS[1:]:
                t = page.locator(".tab-btn", has_text=tab_name).first
                if t.count() > 0:
                    t.click()
                    wait_settled(page, 400)
                    audit_current_view(page, f"product-detail-{tab_name}")

        # ---- Query (#/workbench/new) ----
        page.goto(f"{base}/#/workbench/new", wait_until="domcontentloaded")
        page.wait_for_selector('button[aria-label*="按商品筛选"]:has-text("条")', timeout=15000)
        wait_settled(page, 400)
        audit_current_view(page, "query")
        query_scope_text = ""
        prod_sel_btn = page.locator('button[aria-label*="按商品筛选"]').first
        if prod_sel_btn.count() > 0:
            prod_sel_btn.click()
            page.wait_for_selector('[role="listbox"]', timeout=5000)
            page.wait_for_timeout(150)
            query_scope_text = page.locator('[role="listbox"]').text_content() or ""
            page.keyboard.press("Escape")
            page.wait_for_timeout(100)
        query_text = (page.locator("body").text_content() or "") + " " + query_scope_text
        query_ok = ("2568" in query_text) or ("2,568" in query_text)
        save_shot(page, shots_dir, "05_query_1280x800")

        # ---- Actions (#/actions) ----
        page.goto(f"{base}/#/actions", wait_until="domcontentloaded")
        page.wait_for_selector('[data-testid="action-private-channel-ref"]', timeout=15000)
        wait_settled(page, 500)
        audit_current_view(page, "actions")
        act_text = page.locator("body").text_content() or ""
        act_ok = ("62" in act_text) and ("67.4%" in act_text)
        save_shot(page, shots_dir, "06_actions_1280x800")

        # ---- Reports (#/reports) ----
        page.goto(f"{base}/#/reports", wait_until="domcontentloaded")
        page.wait_for_selector(".report-toc-item", timeout=15000)
        wait_settled(page, 500)
        audit_current_view(page, "reports")
        report_card_count = page.locator(".report-toc-item").count()
        save_shot(page, shots_dir, "07_reports_1280x800")

        # ---- Sources (#/sources) ----
        page.goto(f"{base}/#/sources", wait_until="domcontentloaded")
        page.wait_for_selector('[data-testid="connectors-rbac-switcher"]', timeout=15000)
        wait_settled(page, 500)
        audit_current_view(page, "sources")
        src_text = page.locator("body").text_content() or ""
        src_bad_codes = INTERNAL_CODE_RE.findall(src_text)
        src_rbac_present = page.locator('[data-testid="connectors-rbac-switcher"]').count() == 1
        save_shot(page, shots_dir, "07b_sources_1280x800")

        # ---- #06 part B: isolated context with ?role=product ----
        ctx_prod = browser.new_context(
            viewport={"width": 1280, "height": 800},
            timezone_id="Asia/Shanghai",
            locale="zh-CN",
        )
        page_prod = ctx_prod.new_page()
        attach_error_listeners(page_prod, console_errors, page_errors)
        page_prod.goto(f"{base}/#/workbench?role=product", wait_until="domcontentloaded")
        page_prod.wait_for_selector('[data-testid="overview-cockpit"]', timeout=15000)
        wait_settled(page_prod, 500)
        select_absent = page_prod.locator('[data-testid="topnav-role-select"]').count() == 0
        locked_el = page_prod.locator('[data-testid="topnav-role-locked"]')
        locked_visible = locked_el.count() == 1 and locked_el.is_visible()
        locked_text = locked_el.text_content().strip() if locked_visible else ""
        if locked_visible:
            locked_el.click()
            page_prod.wait_for_timeout(150)
        no_listbox = page_prod.locator('[role="listbox"]').count() == 0
        rbac_locked_ok = select_absent and locked_visible and locked_text == "产品视角" and no_listbox
        ctx_prod.close()

        context.close()
        browser.close()

    # ================= Evaluate All 17 Hard Assertions =================
    record(results, 1, "全站零原生表单", len(native_issues) == 0, "0 native <select> / visible checkboxes" if not native_issues else "; ".join(native_issues))

    kpi_w_ok = len(anchor_weights["kpis"]) == 4 and all(w == 600 for w in anchor_weights["kpis"])
    anchor_ok = kpi_w_ok and anchor_weights["sidePeekTitle"] == 600 and anchor_weights["activeNav"] == 600
    record(
        results,
        2,
        "全站零粗黑体 (<=600) & 锚点字重 600",
        anchor_ok and len(bold_issues) == 0,
        f"kpis={anchor_weights['kpis']}, sidePeek={anchor_weights['sidePeekTitle']}, activeNav={anchor_weights['activeNav']}, violations={len(bold_issues)}" + (f" ({bold_issues[0]})" if bold_issues else ""),
    )

    p0_hex_ok = p0_colors["kpiColor"] == "rgb(141, 57, 55)" and p0_colors["badgeColor"] == "rgb(141, 57, 55)"
    record(
        results,
        3,
        "零纯黑死色 & 零渐变 & P0 砖红对齐 #8D3937",
        p0_hex_ok and len(color_issues) == 0,
        f"kpi={p0_colors['kpiColor']}, badge={p0_colors['badgeColor']}, violations={len(color_issues)}" + (f" ({color_issues[0]})" if color_issues else ""),
    )

    debox_failures = []
    for it in debox_check["items"]:
        if it.get("missing"):
            debox_failures.append(f"{it['label']}:missing")
        else:
            if it["radius"] != it["expectRadius"]:
                debox_failures.append(f"{it['label']}(r={it['radius']}!={it['expectRadius']})")
            if it["checkBorderless"] and it["bt"] != "0px":
                debox_failures.append(f"{it['label']}(bt={it['bt']}!=0px)")
    if debox_check["navHeight"] != 56 or debox_check["navBb"] != "1px":
        debox_failures.append(f"nav(h={debox_check['navHeight']},bb={debox_check['navBb']})")
    if debox_check["badgesBad"]:
        debox_failures.append(f"badges={debox_check['badgesBad'][:2]}")
    record(
        results,
        4,
        "无框子控件 & Stitch 圆角吸附 (6/8/12/16) & 56px 顶栏",
        len(debox_failures) == 0,
        f"nav={debox_check['navHeight']}px/bb={debox_check['navBb']}, items={len(debox_check['items'])}" if not debox_failures else "; ".join(debox_failures),
    )

    btns_ok = (
        len(peek_icons["btns"]) == 3
        and all(b["w"] == 28 and b["h"] == 28 and b["bt"] == "0px" and b["txt"] == "" for b in peek_icons["btns"])
    )
    heading_ok = (
        peek_icons["heading"] == "客户声音详情"
        and "在新页面打开" not in peek_icons["topbarText"]
        and "关闭" not in peek_icons["topbarText"]
        and "<" not in peek_icons["topbarText"]
    )
    record(
        results,
        5,
        "纯图标按钮无冗余文字 & Side-Peek 可收起恢复",
        btns_ok and heading_ok and collapsed_ok and left_full_cls and restored_ok,
        f"heading='{peek_icons['heading']}', btns={len(peek_icons['btns'])} (28x28 borderless), collapse={collapsed_ok}, restore={restored_ok}",
    )

    record(
        results,
        6,
        "RBAC 权限视角控制 (boss 5 视角 / product 锁定只读)",
        role_switch_ok and rbac_locked_ok,
        f"boss={role_switch_detail}, product_locked={rbac_locked_ok} ('{locked_text}')",
    )

    fit_ok = (
        fit_1280["rowCount"] == 5
        and len(fit_1280["failed"]) == 0
        and fit_1280["scrollHeight"] <= fit_1280["vh"] + 2
        and fit_1440["sh"] <= fit_1440["vh"] + 2
        and len(overflow_issues) == 0
    )
    record(
        results,
        7,
        "一屏零滚动驾驶舱 & 全站零横向溢出",
        fit_ok,
        f"1280={fit_1280['scrollHeight']}/{fit_1280['vh']}px (rows={fit_1280['rowCount']}, failed={fit_1280['failed']}), 1440={fit_1440['sh']}/{fit_1440['vh']}px, horiz_overflow={overflow_issues}",
    )

    nav_ok = all(
        not n["missing"] and not n["clipped"] and n["topSpread"] <= 1 and not n["overflow"]
        for n in [nav_800, nav_1280, nav_1440]
    )
    record(
        results,
        8,
        "顶栏三档宽 (800/1280/1440) 5 导航全可见单行零丢项",
        nav_ok,
        f"800={nav_800['missing']}/{len(nav_800['clipped'])}, 1280={nav_1280['missing']}/{len(nav_1280['clipped'])}, 1440={nav_1440['missing']}/{len(nav_1440['clipped'])}",
    )

    q_ok = bool(
        quote_metrics
        and quote_metrics["ratio"] >= 1.75
        and quote_metrics["calloutWidth"] >= quote_metrics["bodyInnerW"] - 2
    )
    record(
        results,
        9,
        "Side-Peek 原话舒适行高 (>=1.75) 与满宽 Callout",
        q_ok,
        json.dumps(quote_metrics, ensure_ascii=False),
    )

    odor_ok = bool(ODOR_KEYWORD_RE.search(p0_1_quote)) and ("脆裂" not in p0_1_quote)
    delta_ok = ("-0.9pp" in p0_2_row_text) and ("-0.9pp" in p0_2_peek_text) and ("-1.0pp" not in p0_2_row_text) and ("-1.0pp" not in p0_2_peek_text)
    record(
        results,
        10,
        "2 处数据微瑕已修 (P0#1 异味原话 & P0#2 -0.9pp)",
        odor_ok and delta_ok,
        f"odor_ok={odor_ok}, delta_ok={delta_ok}",
    )

    m_ok = ov_baseline_ok and prod_ok and tab1_ok and query_ok and act_ok and (report_card_count == 8) and (len(src_bad_codes) == 0) and src_rbac_present and expert_ok
    record(
        results,
        11,
        "M1+M2 全站核心口径零回退",
        m_ok,
        f"ov={ov_baseline_ok}, prod={prod_ok}, tab1={tab1_ok}, query={query_ok}, act={act_ok}, reports={report_card_count}, src_codes={src_bad_codes}, rbac_sw={src_rbac_present}, expert={expert_ok}",
    )

    record(
        results,
        12,
        "全站零控制台/运行时报错",
        len(console_errors) == 0 and len(page_errors) == 0,
        f"console_errors={len(console_errors)}, page_errors={len(page_errors)}" + (f" ({console_errors[:2]} {page_errors[:2]})" if (console_errors or page_errors) else ""),
    )

    # ---- 5 New Incremental Assertions (#13-#17) ----
    act_st = nav_1280["activeStyle"] or {}
    c_pos_ok = (
        nav_1280["allInRow1"]
        and nav_800["allInRow1"]
        and nav_1440["allInRow1"]
        and act_st.get("label") == "总览"
        and act_st.get("bg") == "rgb(239, 245, 250)"
        and act_st.get("color") == "rgb(43, 76, 120)"
        and act_st.get("weight") == 600
    )
    record(
        results,
        13,
        "[新增] 顶栏导航 C 位与高亮验证",
        c_pos_ok,
        f"row1={nav_1280['allInRow1']}/{nav_800['allInRow1']}/{nav_1440['allInRow1']}, active={act_st}",
    )

    cards_ok = all(
        not c.get("missing") and c["bg"] == "rgb(255, 255, 255)" and c["shadow"] != "none"
        for c in porcelain_ov["cards"]
    )
    mat_ok = (
        porcelain_ov["bodyBg"] == "rgb(246, 248, 251)"
        and porcelain_ov["shellBg"] == "rgb(246, 248, 251)"
        and porcelain_ov["calloutBg"] == "rgb(246, 248, 251)"
        and cards_ok
    )
    record(
        results,
        14,
        "[新增] 「钢与瓷」三层材质验证 (#F6F8FB / #FFFFFF / shadow-card)",
        mat_ok,
        f"body={porcelain_ov['bodyBg']}, callout={porcelain_ov['calloutBg']}, cards_ok={cards_ok}",
    )

    kpi1_sub = trunc_check["subs"][0]["text"] if len(trunc_check["subs"]) > 0 else ""
    kpi3_sub = trunc_check["subs"][2]["text"] if len(trunc_check["subs"]) > 2 else ""
    subs_no_trunc = len(trunc_check["subs"]) == 4 and all(s["ok"] for s in trunc_check["subs"])
    trunc_ok = (
        "7/11" in kpi1_sub
        and "890 含星" in kpi3_sub
        and "BS03 · 异味与有害化学残留" in trunc_check["actionText"]
        and "待专家接单" in trunc_check["actionText"]
        and subs_no_trunc
        and trunc_check["line1Ok"]
        and trunc_check["line2Ok"]
    )
    record(
        results,
        15,
        "[新增] 1280×800 零意外截断验证",
        trunc_ok,
        f"kpi1='{kpi1_sub}', kpi3='{kpi3_sub}', line1='{trunc_check['line1Text']}'(ok={trunc_check['line1Ok']}), subs_ok={subs_no_trunc}",
    )

    orphan_ok = bool(delta_badge_info and "+0.5pp 较差" in delta_badge_info["text"] and delta_badge_info["height"] <= 26)
    record(
        results,
        16,
        "[新增] 零孤字折行验证 (+0.5pp 较差单行 height<=26)",
        orphan_ok,
        json.dumps(delta_badge_info, ensure_ascii=False),
    )

    upcoming_nodes = [t for t in track_check if "is-upcoming" in t["cls"]]
    track_ok = (
        len(track_check) == 4
        and all(t["diff"] <= 1.0 for t in track_check)
        and len(upcoming_nodes) >= 1
        and all(u["dotBg"] == "rgb(255, 255, 255)" and u["dotBorder"] == "2px" for u in upcoming_nodes)
    )
    record(
        results,
        17,
        "[新增] 4 步进度轨中心对齐 (<=1px) 与空心未完成节点",
        track_ok,
        f"diffs={[t['diff'] for t in track_check]}, upcoming={[{'bg': u['dotBg'], 'b': u['dotBorder']} for u in upcoming_nodes]}",
    )

    passed = sum(1 for r in results if r["ok"])
    print(f"\nSUMMARY: {passed}/17 PASSED")
    return 0 if passed == 17 else 1


if __name__ == "__main__":
    sys.exit(main())
