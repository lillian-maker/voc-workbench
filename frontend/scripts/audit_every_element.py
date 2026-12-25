#!/usr/bin/env python3
"""
Full-Site Pixel-Level Deep Audit (13 view states x 6 checks) for Sage Customer Voice Workbench.
Read-only against live BS03 DB; captures screenshots when --screenshots-dir is supplied.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, sync_playwright

BASE_URL = "http://localhost:5179"

JS_AUDIT_VIEW = r"""
(opts) => {
  const { viewId, checkCaliberLineHeight = true, checkCardBlankVoid = false, checkTableRows = false } = opts;
  const violations = [];

  const isVisible = (el) => {
    if (!el || el.nodeType !== 1) return false;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };

  const shortTxt = (el) => ((el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim()).slice(0, 48);

  const parsePx = (v) => {
    const n = parseFloat(v || '0');
    return Number.isFinite(n) ? n : 0;
  };

  const ALLOWED_RADII = new Set([0, 6, 8, 12, 16, 9999]);
  const isAllowedRadius = (r) => {
    if (r >= 99) return true;
    for (const a of ALLOWED_RADII) {
      if (Math.abs(r - a) <= 0.6) return true;
    }
    return false;
  };

  // --- 1. Native <select> / visible checkbox ---
  const nativeSelects = Array.from(document.querySelectorAll('select')).filter(isVisible);
  if (nativeSelects.length > 0) {
    violations.push(`[FORM] Native <select> visible: ${nativeSelects.length}`);
  }
  const nativeCheckboxes = Array.from(document.querySelectorAll('input[type="checkbox"]')).filter((el) => {
    if (el.classList.contains('sage-checkbox-input') || el.classList.contains('sr-only')) return false;
    return isVisible(el);
  });
  if (nativeCheckboxes.length > 0) {
    violations.push(`[FORM] Visible native checkbox: ${nativeCheckboxes.length}`);
  }

  // --- 2. Buttons (height, padding symmetry, single-line, radii, primary count, icon-only) ---
  let primaryCount = 0;
  const visibleButtons = Array.from(document.querySelectorAll('button, [role="button"]')).filter((el) => {
    if (!isVisible(el)) return false;
    return true;
  });

  for (const btn of visibleButtons) {
    const cs = getComputedStyle(btn);
    const r = btn.getBoundingClientRect();
    const cls = String(btn.className || '');
    const txt = shortTxt(btn);
    const isIconBtn = cls.includes('sage-icon-btn');
    const isGhostLink =
      cls.includes('cockpit-kpi-cell') ||
      cls.includes('cockpit-queue-row') ||
      cls.includes('cockpit-tonal-row') ||
      cls.includes('cockpit-action-card-btn') ||
      cls.includes('cockpit-inline-link') ||
      cls.includes('cockpit-tonal-link') ||
      cls.includes('top-nav-inline-action') ||
      cls.includes('sage-btn--inline-link') ||
      cls.includes('card-button') ||
      cls.includes('report-toc-item') ||
      cls.includes('drawer-tab') ||
      cls.includes('tab-btn') ||
      cls.includes('top-nav-tab') ||
      cls.includes('top-nav-logo-btn') ||
      cls.includes('top-nav-ghost-btn') ||
      cls.includes('top-nav-popover-link') ||
      cls.includes('sage-select-trigger') ||
      cls.includes('sage-select-option') ||
      cls.includes('sage-segmented-item') ||
      cls.includes('side-peek-more-item') ||
      cls.includes('cmdk-quick-pill') ||
      cls.includes('btn-ghost') && !cls.includes('chart-toggle') && !cls.includes('report-self-check-btn');

    if (isIconBtn) {
      if (Math.abs(r.width - 28) > 1.5 || Math.abs(r.height - 28) > 1.5) {
        violations.push(`[BTN] Icon button size != 28x28: ${r.width.toFixed(1)}x${r.height.toFixed(1)} (${btn.getAttribute('aria-label') || ''})`);
      }
      if (/关闭|在新页面打开/.test(txt)) {
        violations.push(`[BTN] Icon button contains redundant text: "${txt}"`);
      }
      if (parsePx(cs.borderTopWidth) > 0) {
        violations.push(`[BTN] Icon button has border: ${cs.borderTopWidth}`);
      }
      continue;
    }

    if (isGhostLink) continue;

    // Standard action / secondary / primary / tonal / chip / toggle button
    const isPrimaryBg = cs.backgroundColor === 'rgb(57, 99, 151)';
    if (isPrimaryBg && !btn.closest('.dialog-overlay, .modal-panel, .drawer-panel')) {
      primaryCount += 1;
    }

    const h = Math.round(r.height * 10) / 10;
    const isDrawerFooter = Boolean(btn.closest('.drawer-footer'));
    const isAllowedH = isDrawerFooter
      ? Math.abs(h - 44) <= 1.5 || Math.abs(h - 36) <= 1.5 || Math.abs(h - 32) <= 1.5
      : Math.abs(h - 32) <= 1.5 || Math.abs(h - 36) <= 1.5 || Math.abs(h - 40) <= 1.5;

    if (!isAllowedH) {
      // Allow tall multi-line card buttons or pagination/tag chips that aren't .btn/.sage-btn/.top-nav-add-btn/.side-peek-btn
      if (
        cls.includes('btn-primary') ||
        cls.includes('btn-secondary') ||
        cls.includes('btn-danger-outline') ||
        cls.includes('sage-btn--primary') ||
        cls.includes('sage-btn--secondary') ||
        cls.includes('side-peek-btn-') ||
        cls.includes('top-nav-add-btn') ||
        cls.includes('top-nav-cmdk-btn') ||
        cls.includes('chart-toggle') ||
        cls.includes('report-self-check-btn') ||
        cls.includes('cmd-tool-btn')
      ) {
        violations.push(`[BTN] Non-standard button height ${h}px: "${txt}" (${cls.slice(0, 40)})`);
      }
    }

    if (h > 42 && !isDrawerFooter && (cls.includes('btn-') || cls.includes('side-peek-btn-') || cls.includes('top-nav-'))) {
      violations.push(`[BTN] Wrapped/tall button ${h}px: "${txt}"`);
    }

    if (
      cls.includes('btn-primary') ||
      cls.includes('btn-secondary') ||
      cls.includes('sage-btn--') ||
      cls.includes('side-peek-btn-') ||
      cls.includes('top-nav-add-btn')
    ) {
      const rad = parsePx(cs.borderTopLeftRadius);
      if (!isAllowedRadius(rad)) {
        violations.push(`[BTN] Non-snapped radius ${rad}px: "${txt}"`);
      }
    }
  }

  if (primaryCount > 2) {
    violations.push(`[BTN] Too many #396397 primary buttons outside dialogs: ${primaryCount} (max 2)`);
  }

  // --- 3. Text & Typography (truncation, orphan wrap, >=700, pure black, <12px incl. SVG, line-height) ---
  const noTruncSelectors = [
    '.top-nav-tab',
    '.cmd-bar-title',
    '.cockpit-kpi-label',
    '.cockpit-kpi-val',
    '.cockpit-kpi-sub',
    '.cockpit-sec-title',
    '.cockpit-action-line1',
    '.side-peek-title',
    '.side-peek-delta-badge',
    '.sage-badge',
    '.badge',
    '.data-table th',
    '.btn-primary',
    '.btn-secondary',
    '.side-peek-btn-primary',
    '.side-peek-btn-secondary',
    '.top-nav-add-btn',
    '.top-nav-cmdk-btn',
    '.report-export-trigger',
    '.report-self-check-btn',
    'h1',
    'h2',
  ];

  const seenTrunc = new Set();
  for (const sel of noTruncSelectors) {
    for (const el of document.querySelectorAll(sel)) {
      if (!isVisible(el)) continue;
      if (el.closest('.sr-only')) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 10) continue;
      const cs = getComputedStyle(el);
      if (cs.overflow === 'hidden' || cs.overflowX === 'hidden' || cs.textOverflow === 'ellipsis') {
        if (el.scrollWidth > el.clientWidth + 1.5) {
          const key = `${sel}:${shortTxt(el)}`;
          if (!seenTrunc.has(key)) {
            seenTrunc.add(key);
            violations.push(`[TEXT] Truncated "${shortTxt(el)}" (${el.scrollWidth}>${el.clientWidth}px, sel=${sel})`);
          }
        }
      }
    }
  }

  // Orphan wrap on badges / pills
  for (const el of document.querySelectorAll('.sage-badge, .badge, .metric-cmp-tag, .side-peek-delta-badge, .side-peek-status-pill')) {
    if (!isVisible(el)) continue;
    const h = el.getBoundingClientRect().height;
    if (h > 26.5) {
      violations.push(`[TEXT] Badge wrapped (height=${h.toFixed(1)}px > 26px): "${shortTxt(el)}"`);
    }
  }

  // Walk visible elements for font-weight >= 700, rgb(0,0,0), font-size < 12px
  let boldHits = [];
  let blackHits = [];
  let tinyHits = [];
  for (const el of document.querySelectorAll('h1,h2,h3,h4,p,span,div,button,a,th,td,strong,b,label,li,kbd')) {
    if (!isVisible(el)) continue;
    if (el.closest('.sr-only')) continue;
    const hasDirectText = Array.from(el.childNodes).some((n) => n.nodeType === 3 && n.textContent.trim().length > 0);
    if (!hasDirectText) continue;
    const cs = getComputedStyle(el);
    const fw = parseInt(cs.fontWeight, 10) || 400;
    const fs = parsePx(cs.fontSize);
    const color = cs.color;
    const txt = shortTxt(el);
    if (fw >= 700 && boldHits.length < 6) {
      boldHits.push(`"${txt}" fw=${fw}`);
    }
    if (color === 'rgb(0, 0, 0)' && blackHits.length < 6) {
      blackHits.push(`"${txt}"`);
    }
    if (fs > 0 && fs < 11.9 && tinyHits.length < 6) {
      tinyHits.push(`"${txt}" fs=${fs}px`);
    }
  }
  if (boldHits.length > 0) violations.push(`[TYPE] font-weight >= 700 found: ${boldHits.join('; ')}`);
  if (blackHits.length > 0) violations.push(`[TYPE] Pure black rgb(0,0,0) found: ${blackHits.join('; ')}`);
  if (tinyHits.length > 0) violations.push(`[TYPE] font-size < 12px found: ${tinyHits.join('; ')}`);

  // SVG <text> fontSize >= 12 and bounding-box collision detection
  const svgTextsSmall = [];
  const svgOverlaps = [];
  for (const svg of document.querySelectorAll('svg')) {
    if (!isVisible(svg)) continue;
    const textEls = Array.from(svg.querySelectorAll('text')).filter((t) => {
      if (!t.textContent || !t.textContent.trim()) return false;
      const r = t.getBoundingClientRect();
      return r.width > 0 && r.height > 0;
    });
    const rects = [];
    for (const t of textEls) {
      const attrFs = parsePx(t.getAttribute('font-size') || getComputedStyle(t).fontSize);
      if (attrFs > 0 && attrFs < 11.9) {
        svgTextsSmall.push(`"${t.textContent.trim()}"(${attrFs})`);
      }
      const r = t.getBoundingClientRect();
      rects.push({ txt: t.textContent.trim(), l: r.left, r: r.right, t: r.top, b: r.bottom });
    }
    for (let i = 0; i < rects.length; i++) {
      for (let j = i + 1; j < rects.length; j++) {
        const a = rects[i];
        const b = rects[j];
        const ox = Math.min(a.r, b.r) - Math.max(a.l, b.l);
        const oy = Math.min(a.b, b.b) - Math.max(a.t, b.t);
        if (ox > 2.5 && oy > 2.5) {
          svgOverlaps.push(`"${a.txt}" vs "${b.txt}" (${ox.toFixed(1)}x${oy.toFixed(1)}px)`);
        }
      }
    }
  }
  if (svgTextsSmall.length > 0) {
    violations.push(`[SVG] SVG <text> fontSize < 12: ${svgTextsSmall.slice(0, 6).join(', ')}`);
  }
  if (svgOverlaps.length > 0) {
    violations.push(`[SVG] SVG text overlap: ${svgOverlaps.slice(0, 6).join('; ')}`);
  }

  // Long-copy line-height >= 1.75
  if (checkCaliberLineHeight) {
    for (const el of document.querySelectorAll('.side-peek-quote, .quote-zh, .quote-original, .report-prose, .report-summary-box')) {
      if (!isVisible(el)) continue;
      const cs = getComputedStyle(el);
      const fs = parsePx(cs.fontSize);
      const lh = parsePx(cs.lineHeight);
      if (fs > 0 && lh > 0 && lh / fs < 1.74) {
        violations.push(`[TYPE] Tight line-height ${(lh / fs).toFixed(2)} (<1.75) on "${shortTxt(el)}"`);
      }
    }
  }

  // --- 4. Spacing, Table Zero Vertical Borders, Row Height, Horizontal Overflow ---
  if (document.documentElement.scrollWidth > window.innerWidth + 1) {
    violations.push(`[LAYOUT] Horizontal overflow: scrollWidth=${document.documentElement.scrollWidth} > innerWidth=${window.innerWidth}`);
  }

  // Table checks
  for (const tbl of document.querySelectorAll('.data-table')) {
    if (!isVisible(tbl)) continue;
    for (const cell of tbl.querySelectorAll('th, td')) {
      const cs = getComputedStyle(cell);
      if (parsePx(cs.borderLeftWidth) > 0 || parsePx(cs.borderRightWidth) > 0) {
        violations.push(`[TABLE] Vertical border found on "${shortTxt(cell)}"`);
        break;
      }
    }
    if (checkTableRows) {
      const firstRowTd = tbl.querySelector('tbody tr td');
      if (firstRowTd && !tbl.classList.contains('data-table-compact')) {
        const h = firstRowTd.getBoundingClientRect().height;
        if (h < 46 || h > 90) {
          violations.push(`[TABLE] Unexpected tbody row height ${h.toFixed(1)}px`);
        }
      }
    }
  }

  // Card blank voids (Overview cockpit cards)
  if (checkCardBlankVoid) {
    for (const sel of ['.cockpit-opp-block', '[data-testid="cockpit-opp-block"]', '[data-testid="cockpit-actions-block"]', '[data-testid="overview-side-peek"]']) {
      const card = document.querySelector(sel);
      if (!card || !isVisible(card)) continue;
      const cr = card.getBoundingClientRect();
      const children = Array.from(card.querySelectorAll(':scope > *')).filter(isVisible);
      let maxGap = 0;
      for (let i = 1; i < children.length; i++) {
        const prevB = children[i - 1].getBoundingClientRect().bottom;
        const nextT = children[i].getBoundingClientRect().top;
        if (nextT - prevB > maxGap) maxGap = nextT - prevB;
      }
      if (maxGap > 36) {
        violations.push(`[SPACING] Large blank void ${maxGap.toFixed(1)}px inside ${sel} (cardH=${cr.height.toFixed(1)}px)`);
      }
      // Check bottom padding void inside card
      if (children.length > 0) {
        const cs = getComputedStyle(card);
        const pb = parsePx(cs.paddingBottom);
        const lastB = children[children.length - 1].getBoundingClientRect().bottom;
        const extra = cr.bottom - pb - lastB;
        if (extra > 36) {
          violations.push(`[SPACING] Extra bottom void ${extra.toFixed(1)}px inside ${sel}`);
        }
      }
    }
  }

  // --- 5. TopNav & Material Consistency ---
  const topNav = document.querySelector('header.top-nav');
  if (topNav && isVisible(topNav)) {
    const nr = topNav.getBoundingClientRect();
    if (Math.abs(nr.height - 56) > 1.5) {
      violations.push(`[NAV] TopNav height ${nr.height.toFixed(1)}px != 56px`);
    }
    const logo = topNav.querySelector('.top-nav-logo-btn');
    const slash = topNav.querySelector('.top-nav-slash');
    const sku = topNav.querySelector('.top-nav-sku-select .sage-select-trigger');
    if (logo && slash && sku) {
      const lr = logo.getBoundingClientRect();
      const sr = slash.getBoundingClientRect();
      const kr = sku.getBoundingClientRect();
      const g1 = sr.left - lr.right;
      const g2 = kr.left - sr.right;
      if (Math.abs(g1 - g2) > 1.5) {
        violations.push(`[NAV] Asymmetric logo '/' spacing: left=${g1.toFixed(1)}px right=${g2.toFixed(1)}px`);
      }
    }
    const cmdk = topNav.querySelector('[data-testid="topnav-cmdk-btn"]');
    if (cmdk) {
      const hasSvg = Boolean(cmdk.querySelector('svg'));
      const hasKbd = Boolean(cmdk.querySelector('kbd'));
      if (hasSvg || !hasKbd) {
        violations.push(`[NAV] CmdK button icon/keycap mismatch: hasSvg=${hasSvg} hasKbd=${hasKbd}`);
      }
    }
  }

  const bodyBg = getComputedStyle(document.body).backgroundColor;
  if (bodyBg !== 'rgb(246, 248, 251)') {
    violations.push(`[MAT] Canvas background ${bodyBg} != #F6F8FB`);
  }

  return { viewId, violations, primaryCount };
}
"""


def wait_settled(page: Page, timeout_ms: int = 8000) -> float:
    t0 = time.perf_counter()
    page.wait_for_function(
        """() => {
            const loading = document.body.innerText || '';
            return !loading.includes('正在读取客户声音总览')
                && !loading.includes('正在读取商品数据')
                && !loading.includes('正在读取交接动作')
                && !loading.includes('正在读取报告列表');
        }""",
        timeout=timeout_ms,
    )
    page.wait_for_timeout(120)
    return (time.perf_counter() - t0) * 1000.0


def check_topnav_800(page: Page) -> list[str]:
    errs: list[str] = []
    page.set_viewport_size({"width": 800, "height": 800})
    page.wait_for_timeout(150)
    res = page.evaluate(
        """() => {
            const tabs = Array.from(document.querySelectorAll('.top-nav-tab'));
            const out = [];
            for (const t of tabs) {
              const r = t.getBoundingClientRect();
              if (r.right > window.innerWidth + 1 || r.left < -1 || r.top >= 56 || r.height > 40) {
                out.push(`${t.innerText.trim()}: l=${r.left.toFixed(0)} r=${r.right.toFixed(0)} t=${r.top.toFixed(0)}`);
              }
            }
            const overflow = document.documentElement.scrollWidth > window.innerWidth + 1;
            return { count: tabs.length, bad: out, overflow };
        }"""
    )
    if res["count"] != 5 or res["bad"] or res["overflow"]:
        errs.append(f"[NAV-800] count={res['count']} bad={res['bad']} overflow={res['overflow']}")
    page.set_viewport_size({"width": 1280, "height": 800})
    page.wait_for_timeout(120)
    return errs


def run_audit(screenshots_dir: Path | None) -> int:
    if screenshots_dir:
        screenshots_dir.mkdir(parents=True, exist_ok=True)

    console_errors: list[str] = []
    page_errors: list[str] = []
    all_results: list[tuple[str, list[str], str]] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()

        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        def audit(view_id: str, **opts: Any) -> list[str]:
            r = page.evaluate(JS_AUDIT_VIEW, {"viewId": view_id, **opts})
            return list(r["violations"])

        def snap(name: str) -> None:
            if screenshots_dir:
                page.screenshot(path=str(screenshots_dir / name), full_page=False)

        # V01: Overview 1280x800 (cold warm load speed + 4 roles + queue click + close/reopen)
        page.goto(f"{BASE_URL}/#/", wait_until="domcontentloaded")
        ms_v01 = wait_settled(page)
        v01 = audit("V01_overview_1280", checkCardBlankVoid=True)
        if ms_v01 > 1500:
            v01.append(f"[PERF] V01 initial load slow: {ms_v01:.0f}ms")
        # Scroll height check for 1280x800 cockpit
        sh_1280 = page.evaluate("() => document.documentElement.scrollHeight")
        if sh_1280 > 802:
            v01.append(f"[LAYOUT] V01 1280x800 scrollHeight={sh_1280} > 800")
        # Check M1+M2 overview calibers
        ov_txt = page.locator("body").inner_text()
        for token in ["4.21", "49.9", "858", "1,134", "20:41", "-0.9pp" if "-0.9pp" in ov_txt else "异味"]:
            if token not in ov_txt:
                v01.append(f"[CALIBER] Overview missing '{token}'")
        # Check P0 #1 odor quote & P0 #2 -0.9pp
        p0_quote = page.locator('[data-testid="side-peek-quote"]').inner_text()
        if not any(k in p0_quote for k in ["异味", "化学", "塑料", "气味", "烧焦", "刺鼻", "臭", "味道"]):
            v01.append(f"[CALIBER] P0 #1 quote off-topic: {p0_quote[:40]}")
        # Switch queue row 2 (-0.9pp)
        qrows = page.locator('[data-testid="cockpit-queue-row"]')
        if qrows.count() >= 4:
            qrows.nth(1).click()
            page.wait_for_timeout(120)
            p2_txt = page.locator('[data-testid="overview-side-peek"]').inner_text()
            if "-0.9pp" not in p2_txt:
                v01.append("[CALIBER] P0 #2 missing -0.9pp")
            qrows.nth(3).click()
            page.wait_for_timeout(100)
            qrows.nth(0).click()
            page.wait_for_timeout(100)
        # Test close & reopen Side-Peek
        page.locator('[data-testid="side-peek-close-btn"]').click()
        page.wait_for_timeout(100)
        if page.locator('[data-testid="overview-side-peek"]').count() != 0:
            v01.append("[INT] Side-Peek did not close on ×")
        qrows.nth(0).click()
        page.wait_for_timeout(100)
        if page.locator('[data-testid="overview-side-peek"]').count() != 1:
            v01.append("[INT] Side-Peek did not reopen on row click")
        # Check column flush top & bottom + max internal blank gap
        col_align = page.evaluate(
            """() => {
                const l = document.querySelector('.cockpit-left');
                const r = document.querySelector('[data-testid="overview-side-peek"]');
                if (!l || !r) return null;
                const lr = l.getBoundingClientRect();
                const rr = r.getBoundingClientRect();
                return {
                    topDiff: Math.abs(lr.top - rr.top),
                    botDiff: Math.abs(lr.bottom - rr.bottom),
                    leftH: lr.height,
                    rightH: rr.height,
                };
            }"""
        )
        if col_align and (col_align["topDiff"] > 4 or col_align["botDiff"] > 4):
            v01.append(f"[LAYOUT] Cockpit columns not flush: topDiff={col_align['topDiff']:.1f} botDiff={col_align['botDiff']:.1f}")
        # Check role switch for boss & audit every role
        page.locator('[data-testid="topnav-role-select"]').click()
        page.wait_for_timeout(80)
        for rname in ["产品", "品牌", "运营", "客服", "老板"]:
            opt = page.locator('.sage-select-option', has_text=rname).first
            if opt.count() > 0:
                opt.click()
                page.wait_for_timeout(120)
                if rname != "老板":
                    v01.extend([f"[Role:{rname}] {x}" for x in audit(f"V01_role_{rname}", checkCardBlankVoid=True)])
                    page.locator('[data-testid="topnav-role-select"]').click()
                    page.wait_for_timeout(60)
        snap("v01_overview_1280.png")
        all_results.append(("V01 Overview (1280x800 + 5 roles)", v01, f"{ms_v01:.0f}ms sh={sh_1280}"))

        # V02: Overview 1440x900 + TopNav 800x800
        page.set_viewport_size({"width": 1440, "height": 900})
        page.wait_for_timeout(150)
        v02 = audit("V02_overview_1440", checkCardBlankVoid=True)
        sh_1440 = page.evaluate("() => document.documentElement.scrollHeight")
        if sh_1440 > 902:
            v02.append(f"[LAYOUT] V02 1440x900 scrollHeight={sh_1440} > 900")
        snap("v02_overview_1440.png")
        v02.extend(check_topnav_800(page))
        all_results.append(("V02 Overview (1440x900 + 800px nav)", v02, f"sh={sh_1440}"))

        # V03: RBAC locked (?role=product)
        page.goto(f"{BASE_URL}/#/?role=product", wait_until="domcontentloaded")
        ms_v03 = wait_settled(page)
        v03 = audit("V03_rbac_product")
        if page.locator('[data-testid="topnav-role-select"]').count() > 0:
            v03.append("[RBAC] Role select should be locked for ?role=product")
        if "产品视角" not in (page.locator('[data-testid="overview-cmd-bar"]').inner_text()):
            v03.append("[RBAC] Missing 只读 '产品视角' label")
        # Restore boss role
        page.goto(f"{BASE_URL}/#/?role=boss", wait_until="domcontentloaded")
        wait_settled(page)
        all_results.append(("V03 Overview RBAC Locked (?role=product)", v03, f"{ms_v03:.0f}ms"))

        # V04: Products Health Ranking (first switch + cached round-trip <300ms zero flash)
        t0 = time.perf_counter()
        page.locator('.top-nav-tab', has_text="商品").click()
        page.wait_for_selector("table.data-table", timeout=6000)
        ms_v04 = (time.perf_counter() - t0) * 1000.0
        saw_flash = "正在读取商品数据" in page.locator("body").inner_text()
        page.wait_for_timeout(150)
        # Cached round-trip: Products -> Overview -> Products
        page.locator('.top-nav-tab', has_text="总览").click()
        page.wait_for_selector('[data-testid="overview-cockpit"]', timeout=6000)
        t_rt = time.perf_counter()
        page.locator('.top-nav-tab', has_text="商品").click()
        page.wait_for_selector("table.data-table", timeout=6000)
        ms_rt = (time.perf_counter() - t_rt) * 1000.0
        saw_rt_flash = "正在读取商品数据" in page.locator("body").inner_text()
        page.wait_for_timeout(120)
        v04 = audit("V04_products_rank", checkTableRows=True)
        if saw_flash or saw_rt_flash:
            v04.append("[PERF] Products flashed loading skeleton")
        if ms_rt > 300:
            v04.append(f"[PERF] Cached Products round-trip slow: {ms_rt:.0f}ms (>300ms)")
        ptxt = page.locator("body").inner_text()
        for tok in ["858", "49.5%", "38.5%", "12%"]:
            if tok not in ptxt:
                v04.append(f"[CALIBER] Products missing '{tok}'")
        snap("v04_products_1280.png")
        all_results.append(("V04 Products Ranking", v04, f"{ms_v04:.0f}ms rt={ms_rt:.0f}ms"))

        # V05: Products 1+10 Competitor Matrix (看短板 / 看卖点 / 看热度)
        v05: list[str] = []
        seg_matrix = page.locator('.sage-segmented-item', has_text="矩阵").first
        if seg_matrix.count() > 0:
            seg_matrix.click()
            page.wait_for_timeout(160)
        v05.extend(audit("V05_products_matrix_weak"))
        for mlabel in ["看卖点", "看热度", "看短板"]:
            mbtn = page.locator('.sage-segmented-item', has_text=mlabel).first
            if mbtn.count() > 0:
                mbtn.click()
                page.wait_for_timeout(140)
                v05.extend([f"[{mlabel}] {x}" for x in audit(f"V05_matrix_{mlabel}")])
        all_results.append(("V05 Products 1+10 Matrix", v05, "3 modes"))

        # V06: Product Detail 4 Tabs
        seg_rank = page.locator('.sage-segmented-item', has_text="健康排行").first
        if seg_rank.count() > 0:
            seg_rank.click()
            page.wait_for_timeout(120)
        own_link = page.locator('button', has_text="进入本品详情").first
        if own_link.count() == 0:
            own_link = page.locator('tbody tr.is-own-row button, tbody tr.row-own button, tbody tr button').first
        own_link.click()
        page.wait_for_selector('.tabs-bar', timeout=6000)
        page.wait_for_timeout(200)
        v06: list[str] = []
        tab_btns = page.locator('.tabs-bar .tab-btn')
        tab_count = tab_btns.count()
        for i in range(tab_count):
            tab_btns.nth(i).click()
            page.wait_for_timeout(160)
            v06.extend([f"[Tab{i+1}] {x}" for x in audit(f"V06_product_tab_{i+1}")])
        all_results.append((f"V06 Product Detail ({tab_count} Tabs)", v06, f"{tab_count} tabs"))

        # V07: Query Page (empty + real query result state)
        t0 = time.perf_counter()
        page.locator('.top-nav-tab', has_text="查数").click()
        page.wait_for_selector('input[type="text"], textarea', timeout=6000)
        ms_v07 = (time.perf_counter() - t0) * 1000.0
        page.wait_for_timeout(150)
        v07 = audit("V07_query_empty")
        q_scope_txt = ""
        prod_sel_btn = page.locator('button[aria-label*="按商品筛选"]').first
        if prod_sel_btn.count() > 0:
            prod_sel_btn.click()
            page.wait_for_timeout(120)
            lb = page.locator('[role="listbox"]').first
            if lb.count() > 0:
                q_scope_txt = lb.inner_text()
            page.keyboard.press("Escape")
            page.wait_for_timeout(80)
        q_all_txt = page.locator("body").inner_text() + " " + q_scope_txt
        if "2568" not in q_all_txt and "2,568" not in q_all_txt:
            v07.append("[CALIBER] Query missing 2,568 total count")
        q_input = page.locator('input[type="text"]').first
        q_input.fill("异味")
        q_input.press("Enter")
        page.wait_for_timeout(1200)
        v07.extend([f"[Result] {x}" for x in audit("V07_query_result")])
        all_results.append(("V07 Query Page (empty + result)", v07, f"{ms_v07:.0f}ms"))

        # V08: Actions Page (charts, quotes, kanban + 21-day sample expand)
        t0 = time.perf_counter()
        page.locator('.top-nav-tab', has_text="效果回看").click()
        page.wait_for_selector('[data-testid="actions-kanban-board"]', timeout=6000)
        ms_v08 = (time.perf_counter() - t0) * 1000.0
        page.wait_for_timeout(200)
        v08 = audit("V08_actions")
        atxt = page.locator("body").inner_text()
        if "62" not in atxt or "67.4%" not in atxt:
            v08.append("[CALIBER] Actions missing private negative 62 / 67.4%")
        # Check empty kanban height compact
        empty_h = page.evaluate(
            """() => Math.max(0, ...Array.from(document.querySelectorAll('.kanban-col.is-empty')).map(el => el.getBoundingClientRect().height))"""
        )
        if empty_h > 100:
            v08.append(f"[KANBAN] Empty Kanban column still tall: {empty_h:.1f}px")
        snap("v08_actions_top_1280.png")
        page.evaluate("() => window.scrollTo(0, 720)")
        page.wait_for_timeout(120)
        snap("v08_actions_mid_1280.png")
        page.evaluate("() => window.scrollTo(0, 1500)")
        page.wait_for_timeout(120)
        snap("v08_actions_bot_1280.png")
        sample_btn = page.locator('button', has_text="查看 21 天归因示例").first
        if sample_btn.count() > 0:
            sample_btn.click()
            page.wait_for_timeout(180)
            v08.extend([f"[21d] {x}" for x in audit("V08_actions_21d_sample")])
            collapse_btn = page.locator('button', has_text="收起归因示例").first
            if collapse_btn.count() > 0:
                collapse_btn.click()
                page.wait_for_timeout(100)
        page.evaluate("() => window.scrollTo(0, 0)")
        all_results.append(("V08 Actions Page", v08, f"{ms_v08:.0f}ms emptyColH={empty_h:.0f}"))

        # V09: Reports Page (8 TOC + collapsed toolbar + menus + config generator)
        t0 = time.perf_counter()
        page.locator('.top-nav-tab', has_text="报告").click()
        page.wait_for_selector('.reports-layout', timeout=6000)
        ms_v09 = (time.perf_counter() - t0) * 1000.0
        page.wait_for_timeout(250)
        v09 = audit("V09_reports")
        toc_cnt = page.locator('.report-toc-item').count()
        if toc_cnt < 8:
            v09.append(f"[CALIBER] Reports TOC count {toc_cnt} < 8")
        if page.locator('[data-testid="report-export-menu-btn"]').count() != 1:
            v09.append("[BTN] Missing collapsed report-export-menu-btn")
        if page.locator('[data-testid="report-more-btn"]').count() != 1:
            v09.append("[BTN] Missing report-more-btn")
        snap("v09_reports_1280.png")
        # Open export & more menus
        page.locator('[data-testid="report-export-menu-btn"]').click()
        page.wait_for_timeout(100)
        v09.extend([f"[ExportMenu] {x}" for x in audit("V09_reports_export_menu")])
        page.keyboard.press("Escape")
        page.wait_for_timeout(80)
        page.locator('[data-testid="report-more-btn"]').click()
        page.wait_for_timeout(100)
        v09.extend([f"[MoreMenu] {x}" for x in audit("V09_reports_more_menu")])
        page.keyboard.press("Escape")
        page.wait_for_timeout(80)
        # Switch to generator config view if button present
        gen_btn = page.locator('.reports-layout aside button', has_text="新建").first
        if gen_btn.count() == 0:
            gen_btn = page.locator('.reports-layout aside button', has_text="生成").first
        if gen_btn.count() > 0:
            gen_btn.click()
            page.wait_for_timeout(180)
            v09.extend([f"[Config] {x}" for x in audit("V09_reports_config")])
        all_results.append(("V09 Reports Page", v09, f"{ms_v09:.0f}ms toc={toc_cnt}"))

        # V10: Connectors / Sources Page (connections + CSV upload tab)
        t0 = time.perf_counter()
        page.locator('[data-testid="topnav-sources-btn"]').click()
        page.wait_for_selector('[data-testid="topnav-sources-popover"]', timeout=3000)
        page.locator('.top-nav-popover-link').click()
        page.wait_for_selector('[data-testid="connectors-unified-coverage"]', timeout=6000)
        ms_v10 = (time.perf_counter() - t0) * 1000.0
        page.wait_for_timeout(180)
        v10 = audit("V10_sources")
        stxt = page.locator("body").inner_text()
        if "D10" in stxt or "D27" in stxt:
            v10.append("[CALIBER] Sources leaks internal code D10/D27")
        upload_tab = page.locator('.sage-segmented-item, .tab-btn', has_text="上传").first
        if upload_tab.count() > 0:
            upload_tab.click()
            page.wait_for_timeout(150)
            v10.extend([f"[Upload] {x}" for x in audit("V10_sources_upload")])
        snap("v10_sources_1280.png")
        all_results.append(("V10 Sources Page", v10, f"{ms_v10:.0f}ms"))

        # V11: CmdK Modal + Filter Popover + Sources Popover
        page.locator('.top-nav-tab', has_text="总览").click()
        wait_settled(page)
        v11: list[str] = []
        page.locator('[data-testid="topnav-cmdk-btn"]').click()
        page.wait_for_timeout(120)
        v11.extend(audit("V11_cmdk"))
        page.keyboard.press("Escape")
        page.wait_for_timeout(80)
        page.locator('[data-testid="topnav-sources-btn"]').click()
        page.wait_for_timeout(100)
        v11.extend(audit("V11_sources_popover"))
        page.keyboard.press("Escape")
        page.wait_for_timeout(80)
        filter_btn = page.locator('[data-testid="topnav-filter-btn"]')
        if filter_btn.count() > 0:
            filter_btn.click()
            page.wait_for_timeout(100)
            v11.extend(audit("V11_filter_popover"))
            page.keyboard.press("Escape")
        all_results.append(("V11 Popovers & CmdK", v11, "3 overlays"))

        # V12: Unified 3-Tab Drawer (expand Side-Peek & cycle all 3 tabs)
        v12: list[str] = []
        page.locator('[data-testid="side-peek-expand-btn"]').click()
        page.wait_for_selector('.drawer-panel', timeout=4000)
        page.wait_for_timeout(180)
        dtabs = page.locator('.drawer-panel .sage-segmented-item, .drawer-panel .drawer-tab')
        dtab_cnt = dtabs.count()
        if dtab_cnt > 0:
            for ti in range(dtab_cnt):
                dtabs.nth(ti).click()
                page.wait_for_timeout(160)
                v12.extend([f"[DrawerTab{ti+1}] {x}" for x in audit(f"V12_drawer_tab_{ti+1}")])
        else:
            v12.extend(audit("V12_drawer"))
        page.keyboard.press("Escape")
        page.wait_for_timeout(100)
        all_results.append((f"V12 Unified Drawer ({max(1, dtab_cnt)} tabs)", v12, "3 tabs"))

        # V13: Expert Auth Modal + Onboarding (+ 新增监测) + 1440x900 multi-page overflow check
        v13: list[str] = []
        page.locator('[data-testid="topnav-expert-btn"]').click()
        page.wait_for_timeout(160)
        if "物理禁区" not in page.locator("body").inner_text():
            v13.append("[CALIBER] Expert modal missing 物理禁区 footer")
        v13.extend(audit("V13_expert_modal"))
        page.keyboard.press("Escape")
        page.wait_for_timeout(80)
        add_btn = page.locator('[data-testid="topnav-add-btn"]')
        if add_btn.count() > 0:
            add_btn.click()
            page.wait_for_timeout(200)
            v13.extend([f"[Onboarding] {x}" for x in audit("V13_onboarding")])
        # 1440x900 overflow sweep across key routes
        page.set_viewport_size({"width": 1440, "height": 900})
        for rlabel, rhash in [("Overview", "/#/workbench"), ("Products", "/#/products"), ("Actions", "/#/actions"), ("Reports", "/#/reports"), ("Sources", "/#/sources")]:
            page.goto(f"{BASE_URL}{rhash}", wait_until="domcontentloaded")
            page.wait_for_timeout(220)
            sw_res = page.evaluate("() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth })")
            if sw_res["sw"] > sw_res["iw"] + 1:
                v13.append(f"[1440:{rlabel}] overflow {sw_res['sw']}>{sw_res['iw']}")
        all_results.append(("V13 Expert Modal + Onboarding + 1440p", v13, "L1-L4 + 5 routes"))

        browser.close()

    total_violations = 0
    print("=" * 72)
    print("FULL-SITE PIXEL AUDIT REPORT (13 VIEW STATES)")
    print("=" * 72)
    for label, vlist, meta in all_results:
        status = "PASS" if len(vlist) == 0 else f"FAIL ({len(vlist)})"
        print(f"[{status:10s}] {label:<40s} ({meta})")
        for v in vlist:
            print(f"    - {v}")
        total_violations += len(vlist)

    print("-" * 72)
    print(f"Console Errors: {len(console_errors)}")
    for e in console_errors[:10]:
        print(f"    - [CONSOLE] {e}")
    print(f"Page Errors:    {len(page_errors)}")
    for e in page_errors[:10]:
        print(f"    - [PAGE] {e}")
    print(f"TOTAL VIOLATIONS: {total_violations}")
    print("=" * 72)

    return 0 if (total_violations == 0 and len(console_errors) == 0 and len(page_errors) == 0) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots-dir", type=str, default="")
    args = parser.parse_args()
    shot_dir = Path(args.screenshots_dir) if args.screenshots_dir else None
    sys.exit(run_audit(shot_dir))
