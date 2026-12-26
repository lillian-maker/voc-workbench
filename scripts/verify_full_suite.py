#!/usr/bin/env python3
"""
Permanent Consolidated Regression Suite for Sage Customer Voice Workbench.

Covers:
  1. Horizontal overflow gate across 1024x768, 1280x800, 1440x900 on all 11 routes:
     /workbench, /products, /products?section=compare, /products?section=simulator,
     /products/prod_own_bs03, /query, /actions, /reports, /reports?view=present,
     /onboarding, /sources
  2. Sprint 4 Item 3: TopNav SKU & Competitor Quick Switcher (BS03 + 10 competitors + .os-prod-avatar -> 1v1 jump)
  3. Sprint 4 Item 2: QueryPage Self-Serve Bench (slice metrics, ! hover popover, competitor 1v1 CTA)
  4. Sprint 4 Item 1: ActionsPage Closure Loop (task switcher, MetricHint, notes display)
  5. Sprint 4 Item 4: 1024x768 split-screen layout (single-row TopNav <= 76px, zero overflow)
  6. Sprint 3 Regressions: ! hover portal, 1v1 tab, Overview keyboard ArrowDown/ArrowRight,
     5-role focus (品牌), Reports ?view=present hiding TopNav & TOC
  7. Sprint 5 Commercial Elevation:
     - Overview: l1-star-threshold + ! popover, expert-deliverable-preview (2 cards), quote channel/star badges
     - Products default: hero-open-simulator-btn, .os-prod-avatar in ranking table, first-screen rows visible
     - Products 1v1: compare-vs-hero with avatars & VS tug bar
     - Products simulator: star-lift-simulator lever toggling updates star/health/rank + overtaken chips -> 1v1 jump
  8. Sprint 6 Full-Site Commercial Polish:
     - Item 1: /products/prod_own_bs03 header star threshold, simulator jump, 5 tabs kpi-pulse-tile <= 96px, Tab 5 用户心智 scene draft CTA + quote badges
     - Item 2: /reports & /reports?view=present 4-cell Executive Commercial Summary Strip with zero overflow
     - Item 3: /onboarding 1-click sample Amazon parse preview + .os-prod-avatar; /sources health strip with real channel counts
     - Item 4: SageSelect 5-row integer menuHeight <= 286px (0 overlaps, 0 overflows) & StarLiftSimulator distinct lever badges
  9. Full-Site Side-by-Side Card Empty-Void Gate (1280x800 & 1440x900):
     - Every boxed side-by-side card across all routes/tabs has bottomVoidPx < 56 and maxInternalGapPx < 56
  10. Global hygiene: 0 console errors, 0 page errors, 0 HTTP >= 400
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
        "/Users/ll/.gemini/antigravity/brain/84ef1e0d-77f3-4426-93ff-350b8676ff58",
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
    ("products_simulator", "/#/products?section=simulator", '[data-testid="star-lift-simulator"]'),
    ("product_detail", "/#/products/prod_own_bs03", '[data-testid="detail-star-threshold"]'),
    ("query", "/#/query", '[data-testid="query-filter-section"]'),
    ("actions", "/#/actions", '[data-testid="actions-telemetry-strip"]'),
    ("reports", "/#/reports", '[data-testid="report-present-btn"], [data-testid="report-template-workspace"]'),
    ("reports_present", "/#/reports?view=present", '[data-testid="report-present-bar"]'),
    ("onboarding", "/#/onboarding", '[data-testid="onboarding-page"]'),
    ("sources", "/#/sources", '[data-testid="sources-health-strip"]'),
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


VOID_AUDIT_JS = """() => {
  function isVisible(el) {
    if (!el || el.nodeType !== 1) return false;
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0.5 && r.height > 0.5;
  }

  function hasVisualBox(el) {
    const st = getComputedStyle(el);
    const bg = st.backgroundColor;
    const hasBg = bg && bg !== 'rgba(0, 0, 0, 0)' && bg !== 'transparent';
    const hasBorder = (
      (parseFloat(st.borderTopWidth) > 0 && st.borderTopStyle !== 'none') ||
      (parseFloat(st.borderBottomWidth) > 0 && st.borderBottomStyle !== 'none') ||
      (parseFloat(st.borderLeftWidth) > 0 && st.borderLeftStyle !== 'none')
    );
    const hasShadow = st.boxShadow && st.boxShadow !== 'none';
    const hasBgImg = st.backgroundImage && st.backgroundImage !== 'none';
    return hasBg || hasBorder || hasShadow || hasBgImg;
  }

  function descEl(el) {
    if (!el) return '';
    const tid = el.getAttribute('data-testid');
    const cls = (typeof el.className === 'string' ? el.className : '')
      .trim().split(/\\s+/).filter(Boolean).slice(0, 3).join('.');
    let s = el.tagName.toLowerCase();
    if (cls) s += '.' + cls;
    if (tid) s += `[data-testid="${tid}"]`;
    return s;
  }

  function measureCard(card) {
    const st = getComputedStyle(card);
    const cr = card.getBoundingClientRect();
    const padB = parseFloat(st.paddingBottom) || 0;
    const bordB = parseFloat(st.borderBottomWidth) || 0;
    const innerBottom = cr.bottom - padB - bordB;

    let lowestBottom = cr.top;
    const walker = document.createTreeWalker(card, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    let node;
    while ((node = walker.nextNode())) {
      if (node.nodeType === 3) {
        if (!node.textContent || !node.textContent.trim()) continue;
        const p = node.parentElement;
        if (!p || !isVisible(p)) continue;
        let anc = p, outOfFlow = false;
        while (anc && anc !== card) {
          const ast = getComputedStyle(anc);
          if (ast.position === 'absolute' || ast.position === 'fixed') { outOfFlow = true; break; }
          anc = anc.parentElement;
        }
        if (outOfFlow) continue;
        const range = document.createRange();
        range.selectNodeContents(node);
        for (const r of range.getClientRects()) {
          if (r.width > 0.5 && r.height > 0.5 && r.bottom <= cr.bottom + 2 && r.bottom > lowestBottom) {
            lowestBottom = r.bottom;
          }
        }
      } else if (node.nodeType === 1 && isVisible(node)) {
        const tag = node.tagName.toLowerCase();
        if (!['svg', 'img', 'button', 'input', 'textarea', 'canvas', 'hr', 'table', 'select'].includes(tag)) continue;
        let anc = node, outOfFlow = false;
        while (anc && anc !== card) {
          const ast = getComputedStyle(anc);
          if (ast.position === 'absolute' || ast.position === 'fixed') { outOfFlow = true; break; }
          anc = anc.parentElement;
        }
        if (outOfFlow) continue;
        const r = node.getBoundingClientRect();
        if (r.bottom <= cr.bottom + 2 && r.bottom > lowestBottom) lowestBottom = r.bottom;
      }
    }

    for (const el of card.querySelectorAll('button, input, textarea, svg, img, .os-quote-card, .mindset-quote-card, .mindset-scene-row, .mindset-persona-card, .mindset-unmet-card, .os-sim-lever-row, .os-sim-kpi-tile, .os-deliverable-card, .os-comp-card, .actions-note-item, .card, .os-embossed-card')) {
      if (!isVisible(el)) continue;
      let anc = el, outOfFlow = false;
      while (anc && anc !== card) {
        const ast = getComputedStyle(anc);
        if (ast.position === 'absolute' || ast.position === 'fixed') { outOfFlow = true; break; }
        anc = anc.parentElement;
      }
      if (outOfFlow) continue;
      const r = el.getBoundingClientRect();
      if (r.height < cr.height - 24 && r.bottom <= cr.bottom + 2 && r.bottom > lowestBottom) {
        lowestBottom = r.bottom;
      }
    }

    const bottomVoidPx = Math.max(0, Math.round((innerBottom - lowestBottom) * 10) / 10);

    // Also catch stretched empty floor inside .chart-frame-body above .chart-footnote
    let chartBodyVoidPx = 0;
    const cfBody = card.querySelector('.chart-frame-body');
    if (cfBody && isVisible(cfBody)) {
      const cbr = cfBody.getBoundingClientRect();
      const cbBottom = cbr.bottom - (parseFloat(getComputedStyle(cfBody).paddingBottom) || 0);
      let cbLowest = cbr.top;
      for (const kid of cfBody.children) {
        if (!isVisible(kid)) continue;
        const kr = kid.getBoundingClientRect();
        if (kr.bottom > cbLowest && kr.bottom <= cbr.bottom + 2) cbLowest = kr.bottom;
      }
      if (cbLowest > cbr.top + 8) {
        chartBodyVoidPx = Math.max(0, Math.round((cbBottom - cbLowest) * 10) / 10);
      }
    }

    function maxFlowGap(container) {
      const cst = getComputedStyle(container);
      const isRow = (cst.display.includes('flex') && cst.flexDirection.startsWith('row')) ||
                    (cst.display.includes('grid') && cst.gridTemplateColumns.split(' ').length > 1);
      if (isRow) return 0;
      const kids = Array.from(container.children).filter(k => {
        if (!isVisible(k)) return false;
        const kst = getComputedStyle(k);
        return kst.position !== 'absolute' && kst.position !== 'fixed';
      });
      if (kids.length === 1 && kids[0].getBoundingClientRect().height >= cr.height * 0.7) {
        return maxFlowGap(kids[0]);
      }
      if (kids.length < 2) return 0;
      kids.sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top);
      let best = 0;
      for (let i = 1; i < kids.length; i++) {
        const pr = kids[i - 1].getBoundingClientRect();
        const qr = kids[i].getBoundingClientRect();
        if (qr.left >= pr.right - 2) continue;
        best = Math.max(best, Math.round((qr.top - pr.bottom) * 10) / 10);
      }
      return Math.max(0, best);
    }

    return {
      bottomVoidPx: Math.max(bottomVoidPx, chartBodyVoidPx),
      maxInternalGapPx: maxFlowGap(card),
      boxHeight: Math.round(cr.height * 10) / 10,
      selector: descEl(card),
    };
  }

  const hits = [];
  const seen = new Set();
  for (const cont of document.querySelectorAll('*')) {
    if (!isVisible(cont)) continue;
    const cst = getComputedStyle(cont);
    if (!cst.display.includes('grid') && !cst.display.includes('flex')) continue;
    const children = Array.from(cont.children).filter(ch => {
      if (!isVisible(ch)) return false;
      const r = ch.getBoundingClientRect();
      if (r.height < 120 || r.width < 200) return false;
      if (hasVisualBox(ch)) return true;
      const firstVis = Array.from(ch.children).find(isVisible);
      if (firstVis && hasVisualBox(firstVis)) {
        const fr = firstVis.getBoundingClientRect();
        if (fr.height >= 120 && fr.width >= 200 && Math.abs(fr.height - r.height) <= 8) return true;
      }
      return false;
    });
    if (children.length < 2) continue;
    const rows = [];
    for (const ch of children) {
      const top = ch.getBoundingClientRect().top;
      const row = rows.find(r => Math.abs(r[0].getBoundingClientRect().top - top) <= 12);
      if (row) row.push(ch); else rows.push([ch]);
    }
    for (const row of rows) {
      if (row.length < 2) continue;
      const cards = row.map(ch => hasVisualBox(ch) ? ch : (Array.from(ch.children).find(c => isVisible(c) && hasVisualBox(c)) || ch));
      for (const card of cards) {
        if (seen.has(card)) continue;
        seen.add(card);
        const m = measureCard(card);
        if (m.bottomVoidPx >= 56 || m.maxInternalGapPx >= 56) {
          hits.push({ ...m, parent: descEl(cont) });
        }
      }
    }
  }
  return hits;
}"""

HINT_ATTACH_JS = r"""() => {
  function isVis(el) {
    if (!el || el.nodeType !== 1) return false;
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width > 1 && r.height > 1;
  }
  const bad = [];
  for (const btn of document.querySelectorAll('button.info-popover-btn')) {
    if (!isVis(btn)) continue;
    const wrap = btn.closest('.info-popover-wrap') || btn;
    const parent = wrap.parentElement;
    if (!parent) continue;
    const br = btn.getBoundingClientRect();
    let prevRight = null, prevText = '';
    for (const ch of parent.childNodes) {
      if (ch === wrap || (ch.nodeType === 1 && ch.contains(wrap))) break;
      if (ch.nodeType === 1 && isVis(ch)) {
        const cr = ch.getBoundingClientRect();
        if (Math.abs((cr.top + cr.bottom)/2 - (br.top + br.bottom)/2) < 24) {
          prevRight = cr.right;
          prevText = (ch.innerText || '').trim().slice(0, 28);
        }
      } else if (ch.nodeType === 3 && ch.textContent && ch.textContent.trim()) {
        const rng = document.createRange();
        rng.selectNodeContents(ch);
        const cr = rng.getBoundingClientRect();
        if (cr.width > 1) {
          prevRight = cr.right;
          prevText = ch.textContent.trim().slice(0, 28);
        }
      }
    }
    const gap = prevRight !== null ? Math.round((br.left - prevRight) * 10) / 10 : null;
    if (gap === null || gap > 16) {
      bad.push({ label: btn.getAttribute('aria-label') || '', prevText, gapPx: gap, parentClass: parent.className || '' });
    }
  }
  return bad;
}"""

INSET_SYMMETRY_JS = r"""(selector) => {
  const row = document.querySelector(selector);
  if (!row) return null;
  function isVis(el) {
    if (!el || el.nodeType !== 1) return false;
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width > 1 && r.height > 1;
  }
  const kids = Array.from(row.children).filter(isVis);
  if (kids.length < 2) return null;
  const metrics = kids.map(card => {
    const cr = card.getBoundingClientRect();
    let minTop = Infinity, maxBot = -Infinity;
    const walker = document.createTreeWalker(card, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    let node;
    while ((node = walker.nextNode())) {
      if (node.nodeType === 3) {
        if (!node.textContent || !node.textContent.trim()) continue;
        const p = node.parentElement;
        if (!p || !isVis(p)) continue;
        const sc = p.closest('.hbar-scroll-list');
        if (sc) {
          const sr = sc.getBoundingClientRect();
          minTop = Math.min(minTop, sr.top);
          maxBot = Math.max(maxBot, sr.bottom);
          continue;
        }
        const rng = document.createRange();
        rng.selectNodeContents(node);
        const r = rng.getBoundingClientRect();
        if (r.width > 0.5 && r.height > 0.5 && r.top >= cr.top - 2 && r.bottom <= cr.bottom + 2) {
          minTop = Math.min(minTop, r.top);
          maxBot = Math.max(maxBot, r.bottom);
        }
      } else if (node.nodeType === 1 && isVis(node)) {
        const tag = node.tagName.toLowerCase();
        if (['svg', 'button', 'input'].includes(tag) && !node.closest('.hbar-scroll-list')) {
          const r = node.getBoundingClientRect();
          if (r.height < cr.height - 20 && r.top >= cr.top - 2 && r.bottom <= cr.bottom + 2) {
            minTop = Math.min(minTop, r.top);
            maxBot = Math.max(maxBot, r.bottom);
          }
        }
      }
    }
    return {
      h: Math.round(cr.height * 10) / 10,
      topInset: isFinite(minTop) ? Math.round((minTop - cr.top) * 10) / 10 : null,
      botInset: isFinite(maxBot) ? Math.round((cr.bottom - maxBot) * 10) / 10 : null,
    };
  });
  const tops = metrics.map(m => m.topInset).filter(v => v !== null);
  const bots = metrics.map(m => m.botInset).filter(v => v !== null);
  const topDiff = tops.length >= 2 ? Math.round((Math.max(...tops) - Math.min(...tops)) * 10) / 10 : 0;
  const botDiff = bots.length >= 2 ? Math.round((Math.max(...bots) - Math.min(...bots)) * 10) / 10 : 0;
  return { topDiff, botDiff, metrics };
}"""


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
                f"[{tag}] Horizontal overflow gate ({len(MAIN_ROUTES)} routes, sw <= iw+1)",
                len(overflow_issues) == 0,
                json.dumps(route_summary, ensure_ascii=False)
                if not overflow_issues
                else f"OVERFLOW: {overflow_issues}",
            )
            runner.record(
                f"[{tag}] TopNav single-row & <=76px height ({len(MAIN_ROUTES) - 1} non-present routes)",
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
        popover_avatar_count = popover.locator(".os-prod-avatar").count()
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
            "Sprint 4/5 — TopNav SKU Switcher (BS03 + 10 comps + .os-prod-avatar -> 1v1 jump)",
            has_own and comp_count == 10 and popover_avatar_count >= 11 and nav_ok,
            f"hasOwn={has_own}, compCount={comp_count}, avatars={popover_avatar_count}, target={first_comp_id}, hash={current_hash}",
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

        # 2C. Sprint 4 Item 1: ActionsPage Closure Loop (switcher hidden when <=1 task)
        page.goto(f"{base_url}/#/actions", wait_until="networkidle")
        page.wait_for_selector('[data-testid="actions-row-2"]', timeout=15000)
        page.wait_for_timeout(350)

        switcher = page.locator('[data-testid="actions-task-switcher"]')
        switcher_present = switcher.count() > 0
        pill_count = switcher.locator(".actions-task-pill").count() if switcher_present else 0
        active_pill_count = switcher.locator(".actions-task-pill.is-active").count() if switcher_present else 0
        ledger_rows = page.locator(".actions-ledger-table-wrap tbody tr").count()
        switcher_ok = (not switcher_present) if ledger_rows <= 1 else (pill_count >= 2 and active_pill_count == 1)

        # Verify equal-height alignment on actions-row-2
        actions_row2_geom = page.evaluate(
            """() => {
                const row = document.querySelector('[data-testid="actions-row-2"]');
                if (!row) return null;
                const cards = Array.from(row.children).filter(el => el.getBoundingClientRect().width > 100);
                if (cards.length < 2) return null;
                const l = cards[0].getBoundingClientRect();
                const r = cards[1].getBoundingClientRect();
                return { leftH: Math.round(l.height * 10) / 10, rightH: Math.round(r.height * 10) / 10, diff: Math.round(Math.abs(l.height - r.height) * 10) / 10 };
            }"""
        )
        actions_row2_equal = bool(actions_row2_geom and actions_row2_geom["diff"] <= 2)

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
            switcher.locator(".actions-task-pill").nth(1).click()
            page.wait_for_timeout(200)
            switcher.locator(".actions-task-pill").nth(0).click()
            page.wait_for_timeout(200)

        page.screenshot(path=str(shot_dir / "sprint4_actions_loop.png"), full_page=False)

        runner.record(
            "Sprint 4 Item 1 — ActionsPage closure loop + equal-height Row 2 + MetricHint",
            switcher_ok and actions_row2_equal and actions_hint_res["ok"] and (notes_visible or note_composer_ok),
            f"switcherPresent={switcher_present}, pills={pill_count}, ledger={ledger_rows}, row2={actions_row2_geom}, notesBox={notes_visible}, composer={note_composer_ok}, hintOk={actions_hint_res['ok']}",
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

        # 2F2. Sprint 5: Products default view (1280x800) — hero simulator CTA, avatars, first-screen rows + screenshot
        page.goto(f"{base_url}/#/products", wait_until="networkidle")
        page.wait_for_selector('[data-testid="products-health-ranking-table"]', timeout=15000)
        page.wait_for_timeout(350)
        prod_default = page.evaluate(
            """() => {
                const simBtn = document.querySelector('[data-testid="hero-open-simulator-btn"]');
                const table = document.querySelector('[data-testid="products-health-ranking-table"]');
                const avatars = table ? table.querySelectorAll('.os-prod-avatar').length : 0;
                const rows = table ? Array.from(table.querySelectorAll('tbody tr')) : [];
                const visibleRows = rows.filter(r => {
                    const rect = r.getBoundingClientRect();
                    return rect.height > 0 && rect.top < window.innerHeight && rect.bottom <= window.innerHeight + 6;
                }).length;
                const simRect = simBtn ? simBtn.getBoundingClientRect() : null;
                return {
                    simBtnVisible: !!(simRect && simRect.width > 0 && simRect.height > 0),
                    avatars,
                    totalRows: rows.length,
                    visibleRows,
                };
            }"""
        )
        page.screenshot(path=str(shot_dir / "sprint5_products_ranking_avatars.png"), full_page=False)
        runner.record(
            "Sprint 5 — Products default view (hero simulator CTA + .os-prod-avatar + first-screen rows @1280x800)",
            prod_default["simBtnVisible"] and prod_default["avatars"] >= 11 and prod_default["visibleRows"] >= 2,
            json.dumps(prod_default, ensure_ascii=False),
        )

        # 2G. Zero errors across entire 1280x800 interactive phase
        runner.record(
            "Interactive Suite (1280x800) — zero console/page/HTTP>=400 errors",
            len(console_errors) == 0 and len(page_errors) == 0 and len(http_errors) == 0,
            f"console={len(console_errors)}, page={len(page_errors)}, http={len(http_errors)}"
            + (f" | {console_errors[:2]} {page_errors[:2]} {http_errors[:2]}" if (console_errors or page_errors or http_errors) else ""),
        )

        ctx.close()

        # ────────────────────────────────────────────────────────────────────
        # PHASE 3: Sprint 5 Commercial Elevation Suite & 1440x900 Screenshots
        # ────────────────────────────────────────────────────────────────────
        vw5, vh5 = 1440, 900
        ctx5 = browser.new_context(viewport={"width": vw5, "height": vh5})
        page5 = ctx5.new_page()
        c5_err, p5_err, h5_err = attach_error_listeners(page5)

        # 3A. Sprint 5 Overview: star threshold pill + ! popover + 2 deliverable cards + quote badges
        page5.goto(f"{base_url}/#/workbench", wait_until="networkidle")
        page5.wait_for_selector('[data-testid="l1-star-threshold"]', timeout=15000)
        page5.wait_for_selector('[data-testid="expert-deliverable-preview"]', timeout=10000)
        page5.wait_for_timeout(350)

        ov_s5 = page5.evaluate(
            """() => {
                const pill = document.querySelector('[data-testid="l1-star-threshold"]');
                const deliv = document.querySelector('[data-testid="expert-deliverable-preview"]');
                const delivCards = deliv ? deliv.querySelectorAll('.os-deliverable-card').length : 0;
                const chBadge = document.querySelector('.os-quote-channel-badge');
                const starBadge = document.querySelector('.os-quote-star-badge');
                const focusBox = document.querySelector('.os-lower-summary--focus');
                const strip = document.querySelector('[data-testid="overview-telemetry-strip"]');
                const stripRect = strip ? strip.getBoundingClientRect() : null;
                return {
                    pillText: pill ? pill.innerText.trim() : '',
                    delivCards,
                    chBadgeText: chBadge ? chBadge.innerText.trim() : '',
                    starBadgeText: starBadge ? starBadge.innerText.trim() : '',
                    hasFocusBox: !!focusBox,
                    stripHeight: stripRect ? Math.round(stripRect.height * 10) / 10 : null,
                };
            }"""
        )
        page5.screenshot(path=str(shot_dir / "sprint5_overview_commercial.png"), full_page=False)

        star_hint_btn = page5.locator('[data-testid="l1-star-threshold"] [data-testid="metric-hint-star_threshold"]').first
        star_hint_res = verify_popover_in_viewport(page5, star_hint_btn, vw5, vh5)

        runner.record(
            "Sprint 5 — Overview commercial (l1-star-threshold + ! popover + 2 deliverables + quote badges)",
            bool(ov_s5["pillText"])
            and star_hint_res["ok"]
            and ov_s5["delivCards"] == 2
            and bool(ov_s5["chBadgeText"])
            and bool(ov_s5["starBadgeText"])
            and (ov_s5["stripHeight"] is not None and ov_s5["stripHeight"] <= 36),
            f"{json.dumps(ov_s5, ensure_ascii=False)}, starHintOk={star_hint_res['ok']}",
        )

        # 3B. Sprint 5 Products 1v1 对比: symmetric 2-zone compare-vs-hero
        page5.goto(f"{base_url}/#/products?section=compare", wait_until="networkidle")
        page5.wait_for_selector('[data-testid="compare-vs-hero"]', timeout=15000)
        page5.wait_for_timeout(350)
        vs_hero = page5.evaluate(
            """() => {
                const hero = document.querySelector('[data-testid="compare-vs-hero"]');
                if (!hero) return { ok: false };
                const avatars = hero.querySelectorAll('.os-prod-avatar').length;
                const vsBadge = hero.querySelector('.os-compare-vs-badge');
                const compSub = hero.querySelector('.os-compare-fighter.is-comp .os-compare-side-sub');
                const actions = hero.querySelector('.os-compare-hero-actions');
                const tug = hero.querySelector('.os-compare-score-tug');
                return {
                    ok: avatars >= 2 && !!vsBadge && !!compSub && !!compSub.textContent.trim() && !!actions && !tug,
                    avatars,
                    vsText: vsBadge ? vsBadge.innerText.trim() : '',
                    compSubText: compSub ? compSub.innerText.trim() : '',
                    hasActions: !!actions,
                    hasLegacyTug: !!tug,
                };
            }"""
        )
        page5.screenshot(path=str(shot_dir / "sprint5_products_vs_hero.png"), full_page=False)
        runner.record(
            "Sprint 5 — Products 1v1 compare-vs-hero (2 avatars + VS badge + mirrored comp sub + actions)",
            bool(vs_hero.get("ok")),
            json.dumps(vs_hero, ensure_ascii=False),
        )

        # 3C. Sprint 5 Products 提星模拟: dynamic lever toggle + overtaken chips -> 1v1 jump
        page5.goto(f"{base_url}/#/products?section=simulator", wait_until="networkidle")
        page5.wait_for_selector('[data-testid="star-lift-simulator"]', timeout=15000)
        page5.wait_for_timeout(350)

        # Capture simulator screenshot with default checked levers (P0 + #1 dim)
        page5.locator('[data-testid="star-lift-simulator"]').scroll_into_view_if_needed()
        page5.wait_for_timeout(200)
        page5.screenshot(path=str(shot_dir / "sprint5_star_lift_simulator.png"), full_page=False)

        def read_sim_state():
            return page5.evaluate(
                """() => {
                    const r = document.querySelector('[data-testid="sim-projected-rating"] .os-sim-kpi-val')?.textContent?.trim() || '';
                    const h = document.querySelector('[data-testid="sim-projected-health"] .os-sim-kpi-val')?.textContent?.trim() || '';
                    const rk = document.querySelector('[data-testid="sim-projected-rank"] .os-sim-kpi-val')?.textContent?.trim() || '';
                    const chips = document.querySelectorAll('[data-testid^="sim-overtake-"]').length;
                    return { rating: r, health: h, rank: rk, overtakes: chips };
                }"""
            )

        state_default = read_sim_state()
        page5.locator('[data-testid="sim-reset-btn"]').click()
        page5.wait_for_timeout(200)
        state_reset = read_sim_state()

        page5.locator('[data-testid="sim-select-all-btn"]').click()
        page5.wait_for_timeout(200)
        state_all = read_sim_state()

        # Toggle individual lever off to confirm per-lever reactivity
        first_lever = page5.locator('[data-testid^="sim-lever-"]').first
        first_lever.click()
        page5.wait_for_timeout(200)
        state_toggled = read_sim_state()

        # Re-select all and click first overtaken competitor chip -> jumps to 1v1 compare
        page5.locator('[data-testid="sim-select-all-btn"]').click()
        page5.wait_for_timeout(200)
        first_chip = page5.locator('[data-testid^="sim-overtake-"]').first
        chip_id = (first_chip.get_attribute("data-testid") or "").replace("sim-overtake-", "")
        first_chip.click()
        page5.wait_for_selector('[data-testid="compare-vs-hero"]', timeout=10000)
        page5.wait_for_timeout(250)
        sim_jump_hash = page5.evaluate("() => window.location.hash")
        sim_jump_ok = "section=compare" in sim_jump_hash and f"comp={chip_id}" in sim_jump_hash

        sim_ok = (
            state_default["rating"] != state_reset["rating"]
            and state_default["health"] != state_reset["health"]
            and state_default["rank"] != state_reset["rank"]
            and state_default["overtakes"] > 0
            and state_reset["overtakes"] == 0
            and state_all["overtakes"] >= state_default["overtakes"]
            and state_toggled["health"] != state_all["health"]
            and sim_jump_ok
        )
        runner.record(
            "Sprint 5 — StarLiftSimulator lever toggle (star/health/rank/overtakes) + chip -> 1v1 jump",
            sim_ok,
            f"default={state_default}, reset={state_reset}, all={state_all}, toggled={state_toggled}, jumpHash={sim_jump_hash}",
        )

        runner.record(
            "Sprint 5 Suite (1440x900) — zero console/page/HTTP>=400 errors",
            len(c5_err) == 0 and len(p5_err) == 0 and len(h5_err) == 0,
            f"console={len(c5_err)}, page={len(p5_err)}, http={len(h5_err)}"
            + (f" | {c5_err[:2]} {p5_err[:2]} {h5_err[:2]}" if (c5_err or p5_err or h5_err) else ""),
        )

        # ────────────────────────────────────────────────────────────────────
        # PHASE 4: Sprint 6 Full-Site Polish & Remaining Views Suite (1440x900)
        # ────────────────────────────────────────────────────────────────────
        c6_err: list[str] = []
        p6_err: list[str] = []
        h6_err: list[str] = []
        page5.on("console", lambda m: c6_err.append(m.text) if m.type == "error" else None)
        page5.on("pageerror", lambda e: p6_err.append(str(e)))
        page5.on(
            "response",
            lambda r: h6_err.append(f"{r.status} {r.request.method} {r.url}")
            if r.status >= 400
            else None,
        )

        # 4A. Sprint 6 Item 1: Single-product detail (/products/prod_own_bs03) & Tab 5 用户心智
        page5.goto(f"{base_url}/#/products/prod_own_bs03", wait_until="networkidle")
        page5.wait_for_selector('[data-testid="detail-star-threshold"]', timeout=15000)
        page5.wait_for_timeout(300)

        star_pill_visible = page5.locator('[data-testid="detail-star-threshold"]').is_visible()
        tabs_loc = page5.locator('[role="tablist"][aria-label="单品分析维度"] [role="tab"]')
        tab_count = tabs_loc.count()
        tab_kpi_heights: dict[str, list[float]] = {}
        max_kpi_h = 0.0
        for ti in range(tab_count):
            tbtn = tabs_loc.nth(ti)
            tname = tbtn.inner_text().strip()
            tbtn.click()
            page5.wait_for_timeout(260)
            hs = page5.evaluate(
                """() => Array.from(document.querySelectorAll('.kpi-pulse-tile'))
                    .map(el => Math.round(el.getBoundingClientRect().height * 10) / 10)
                    .filter(h => h > 0)"""
            )
            tab_kpi_heights[tname] = hs
            if hs:
                max_kpi_h = max(max_kpi_h, max(hs))

        # Test detail-open-simulator-btn navigation
        page5.locator('[data-testid="detail-open-simulator-btn"]').click()
        page5.wait_for_selector('[data-testid="star-lift-simulator"]', timeout=10000)
        page5.wait_for_timeout(250)
        detail_sim_hash = page5.evaluate("() => window.location.hash")
        detail_sim_ok = "section=simulator" in detail_sim_hash

        # Navigate directly to ?tab=mindset and capture screenshot
        page5.goto(f"{base_url}/#/products/prod_own_bs03?tab=mindset", wait_until="networkidle")
        page5.wait_for_selector('[data-testid="mindset-scene-draft-btn"]', timeout=15000)
        page5.wait_for_timeout(350)
        mindset_check = page5.evaluate(
            """() => {
                const activeTab = document.querySelector('[role="tablist"][aria-label="单品分析维度"] [role="tab"][aria-selected="true"]');
                const draftBtn = document.querySelector('[data-testid="mindset-scene-draft-btn"]');
                const chBadges = document.querySelectorAll('.mindset-quote-card .os-quote-channel-badge').length;
                const starBadges = document.querySelectorAll('.mindset-quote-card .os-quote-star-badge').length;
                const starPill = document.querySelector('[data-testid="detail-star-threshold"]');
                const simBtn = document.querySelector('[data-testid="detail-open-simulator-btn"]');
                return {
                    activeTabText: activeTab ? activeTab.textContent.trim() : '',
                    draftBtnVisible: !!(draftBtn && draftBtn.getBoundingClientRect().height > 0),
                    chBadges,
                    starBadges,
                    hasHeaderPill: !!starPill,
                    hasSimBtn: !!simBtn,
                };
            }"""
        )
        page5.screenshot(path=str(shot_dir / "sprint6_product_detail_mindset.png"), full_page=True)

        runner.record(
            "Sprint 6 Item 1 — Product Detail header + simulator jump + 5 tabs (.kpi-pulse-tile <= 96px) + Tab 5 用户心智",
            star_pill_visible
            and tab_count == 5
            and max_kpi_h <= 96.0
            and detail_sim_ok
            and mindset_check["activeTabText"] == "用户心智"
            and mindset_check["draftBtnVisible"]
            and mindset_check["chBadges"] >= 1
            and mindset_check["starBadges"] >= 1,
            f"tabs={tab_count}, maxKpiH={max_kpi_h}, simHash={detail_sim_hash}, mindset={json.dumps(mindset_check, ensure_ascii=False)}",
        )

        # 4B. Sprint 6 Item 2: Reports & ?view=present 4-cell Executive Commercial Summary Strip
        page5.goto(f"{base_url}/#/reports", wait_until="networkidle")
        page5.wait_for_selector('[data-testid="report-exec-strip"]', timeout=15000)
        page5.wait_for_timeout(300)
        rpt_normal = page5.evaluate(
            """() => {
                const strip = document.querySelector('[data-testid="report-exec-strip"]');
                const cells = strip ? strip.querySelectorAll('.report-exec-cell').length : 0;
                const sw = document.documentElement.scrollWidth;
                const iw = window.innerWidth;
                return { cells, okOverflow: sw <= iw + 1, sw, iw };
            }"""
        )

        page5.goto(f"{base_url}/#/reports?view=present", wait_until="networkidle")
        page5.wait_for_selector('[data-testid="report-exec-strip"]', timeout=15000)
        page5.wait_for_timeout(350)
        rpt_present = page5.evaluate(
            """() => {
                const strip = document.querySelector('[data-testid="report-exec-strip"]');
                const cells = strip ? strip.querySelectorAll('.report-exec-cell').length : 0;
                const sw = document.documentElement.scrollWidth;
                const iw = window.innerWidth;
                return { cells, okOverflow: sw <= iw + 1, sw, iw };
            }"""
        )
        page5.screenshot(path=str(shot_dir / "sprint6_report_exec_present.png"), full_page=False)

        runner.record(
            "Sprint 6 Item 2 — Reports & ?view=present 4-cell report-exec-strip (zero overflow)",
            rpt_normal["cells"] == 4
            and rpt_normal["okOverflow"]
            and rpt_present["cells"] == 4
            and rpt_present["okOverflow"],
            f"normal={json.dumps(rpt_normal)}, present={json.dumps(rpt_present)}",
        )

        # 4C. Sprint 6 Item 3: Onboarding 1-click sample Amazon parse & Sources Health Strip
        page5.goto(f"{base_url}/#/onboarding", wait_until="networkidle")
        page5.wait_for_selector('[data-testid="onboarding-sample-amazon"]', timeout=15000)
        page5.wait_for_timeout(300)
        page5.locator('[data-testid="onboarding-sample-amazon"]').click()
        page5.wait_for_selector('[data-testid="onboarding-parsed-preview"]', timeout=10000)
        page5.wait_for_timeout(350)
        onb_check = page5.evaluate(
            """() => {
                const preview = document.querySelector('[data-testid="onboarding-parsed-preview"]');
                const avatars = preview ? preview.querySelectorAll('.os-prod-avatar').length : 0;
                const text = preview ? preview.innerText.trim() : '';
                return { visible: !!preview, avatars, textSample: text.slice(0, 60) };
            }"""
        )
        page5.screenshot(path=str(shot_dir / "sprint6_onboarding_parsed.png"), full_page=False)

        page5.goto(f"{base_url}/#/sources", wait_until="networkidle")
        page5.wait_for_selector('[data-testid="sources-health-strip"]', timeout=15000)
        page5.wait_for_timeout(350)
        src_check = page5.evaluate(
            """() => {
                const strip = document.querySelector('[data-testid="sources-health-strip"]');
                const vals = strip ? Array.from(strip.querySelectorAll('.sources-health-val')).map(el => el.innerText.trim()) : [];
                const hasDigits = vals.some(v => /\\d/.test(v));
                return { visible: !!strip, valCount: vals.length, vals, hasDigits };
            }"""
        )
        page5.screenshot(path=str(shot_dir / "sprint6_sources_health_strip.png"), full_page=False)

        runner.record(
            "Sprint 6 Item 3 — Onboarding 1-click Amazon parse (.os-prod-avatar) & Sources health strip",
            onb_check["visible"]
            and onb_check["avatars"] >= 1
            and src_check["visible"]
            and src_check["valCount"] >= 3
            and src_check["hasDigits"],
            f"onboarding={json.dumps(onb_check, ensure_ascii=False)}, sources={json.dumps(src_check, ensure_ascii=False)}",
        )

        # 4D. Sprint 6 Item 4: SageSelect 5-row integer menuHeight <= 286px & StarLiftSimulator distinct lever badges
        page5.goto(f"{base_url}/#/products?section=compare", wait_until="networkidle")
        page5.wait_for_selector('[data-testid="compare-competitor-select"]', timeout=15000)
        page5.wait_for_timeout(300)
        page5.locator('[data-testid="compare-competitor-select"]').click()
        page5.wait_for_selector('.sage-select-menu [role="option"]', timeout=5000)
        page5.wait_for_timeout(200)
        select_check = page5.evaluate(
            """() => {
                const menu = document.querySelector('.os-compare-vs-hero .sage-select-menu') || document.querySelector('.sage-select-menu');
                if (!menu) return { ok: false, error: 'no menu' };
                const mr = menu.getBoundingClientRect();
                const opts = Array.from(menu.querySelectorAll('[role="option"]'));
                let overlaps = 0;
                for (let i = 1; i < opts.length; i++) {
                    const prev = opts[i - 1].getBoundingClientRect();
                    const curr = opts[i].getBoundingClientRect();
                    if (curr.top < prev.bottom - 0.5) overlaps++;
                }
                const horizOverflow = menu.scrollWidth > menu.clientWidth + 1;
                const vpOverflow = mr.right > window.innerWidth + 1 || mr.bottom > window.innerHeight + 1;
                return {
                    menuHeight: Math.round(mr.height * 10) / 10,
                    optionCount: opts.length,
                    overlaps,
                    horizOverflow,
                    vpOverflow,
                    ok: mr.height <= 286 && overlaps === 0 && !horizOverflow && !vpOverflow,
                };
            }"""
        )
        page5.keyboard.press("Escape")

        page5.goto(f"{base_url}/#/products?section=simulator", wait_until="networkidle")
        page5.wait_for_selector('[data-testid="sim-levers-list"]', timeout=15000)
        page5.wait_for_timeout(300)
        lever_badges = page5.evaluate(
            """() => {
                const rows = Array.from(document.querySelectorAll('[data-testid="sim-levers-list"] .os-sim-lever-row'));
                const tags = rows.map(r => {
                    const b = r.querySelector('.sage-badge, [class*="badge"]');
                    return b ? b.innerText.trim() : '';
                });
                const nonP0 = rows
                    .filter(r => !(r.getAttribute('data-testid') || '').includes('clear_p0'))
                    .map(r => {
                        const b = r.querySelector('.sage-badge, [class*="badge"]');
                        return b ? b.innerText.trim() : '';
                    })
                    .filter(Boolean);
                const c1 = nonP0.filter(t => t === '头号短板').length;
                const c2 = nonP0.filter(t => t === '第二短板').length;
                const cRest = nonP0.filter(t => t === '高频短板').length;
                return {
                    allTags: tags,
                    nonP0,
                    c1,
                    c2,
                    cRest,
                    ok: c1 === 1 && c2 === 1 && cRest === Math.max(0, nonP0.length - 2) && nonP0.length >= 2,
                };
            }"""
        )

        runner.record(
            "Sprint 6 Item 4 — SageSelect menuHeight<=286 (0 overlaps/overflows) & StarLiftSimulator distinct lever badges",
            bool(select_check.get("ok")) and bool(lever_badges.get("ok")),
            f"select={json.dumps(select_check, ensure_ascii=False)}, levers={json.dumps(lever_badges, ensure_ascii=False)}",
        )

        runner.record(
            "Sprint 6 Suite (1440x900) — zero console/page/HTTP>=400 errors",
            len(c6_err) == 0 and len(p6_err) == 0 and len(h6_err) == 0,
            f"console={len(c6_err)}, page={len(p6_err)}, http={len(h6_err)}"
            + (f" | {c6_err[:2]} {p6_err[:2]} {h6_err[:2]}" if (c6_err or p6_err or h6_err) else ""),
        )

        ctx5.close()

        # ────────────────────────────────────────────────────────────────────
        # PHASE 5: Full-Site Side-by-Side Card Empty-Void Gate (1280 & 1440)
        # ────────────────────────────────────────────────────────────────────
        for vvw, vvh in [(1280, 800), (1440, 900)]:
            vtag = f"{vvw}x{vvh}"
            vctx = browser.new_context(viewport={"width": vvw, "height": vvh})
            vpage = vctx.new_page()
            void_hits: list[dict] = []
            hint_hits: list[dict] = []
            inset_hits: list[dict] = []

            def collect_voids(view_label: str) -> None:
                vpage.wait_for_timeout(280)
                for hit in vpage.evaluate(VOID_AUDIT_JS):
                    hit["view"] = view_label
                    void_hits.append(hit)
                for bh in vpage.evaluate(HINT_ATTACH_JS):
                    bh["view"] = view_label
                    hint_hits.append(bh)

            def check_insets(view_label: str, sel: str, max_top: float = 4.0, max_bot: float = 8.0) -> None:
                res = vpage.evaluate(INSET_SYMMETRY_JS, sel)
                if res and (res["topDiff"] > max_top or res["botDiff"] > max_bot):
                    inset_hits.append({"view": view_label, "sel": sel, **res})

            # 1. #/workbench (default + odor + opportunity)
            vpage.goto(f"{base_url}/#/workbench", wait_until="networkidle")
            vpage.wait_for_selector('[data-testid="overview-decision-os"]', timeout=15000)
            collect_voids("#/workbench(default)")
            for lbl in ["异味与有害", "高性价比"]:
                loc = vpage.locator("button", has_text=lbl)
                if loc.count() > 0:
                    loc.first.click()
                    collect_voids(f"#/workbench({lbl})")

            # 2. #/products (default, compare, simulator default & reset)
            vpage.goto(f"{base_url}/#/products", wait_until="networkidle")
            vpage.wait_for_selector('[data-testid="products-health-ranking-table"]', timeout=15000)
            collect_voids("#/products(default)")
            vpage.goto(f"{base_url}/#/products?section=compare", wait_until="networkidle")
            vpage.wait_for_selector('[data-testid="products-compare-panel"]', timeout=15000)
            collect_voids("#/products(compare)")
            vpage.goto(f"{base_url}/#/products?section=simulator", wait_until="networkidle")
            vpage.wait_for_selector('[data-testid="star-lift-simulator"]', timeout=15000)
            collect_voids("#/products(simulator-default)")
            vpage.locator('[data-testid="sim-reset-btn"]').click()
            collect_voids("#/products(simulator-reset)")

            # 3. #/products/prod_own_bs03 (ALL 5 tabs)
            vpage.goto(f"{base_url}/#/products/prod_own_bs03", wait_until="networkidle")
            vpage.wait_for_selector('[data-testid="product-detail-page"]', timeout=15000)
            dtabs = vpage.locator('[role="tablist"][aria-label="单品分析维度"] [role="tab"]')
            for ti in range(dtabs.count()):
                tn = dtabs.nth(ti).inner_text().strip()
                dtabs.nth(ti).click()
                collect_voids(f"#/products/prod_own_bs03({tn})")
                if tn == "用户心智":
                    check_insets("#/products/prod_own_bs03(用户心智)", '[data-testid="mindset-three-cols"]')
                elif tn == "口碑与履约":
                    check_insets("#/products/prod_own_bs03(口碑与履约)", '[data-testid="product-nps-rating-row"]')

            # 3b. #/products/prod_comp_07 -> 口碑与履约 (RatingDistributionCard vs NPS trend)
            vpage.goto(f"{base_url}/#/products/prod_comp_07", wait_until="networkidle")
            vpage.wait_for_selector('[data-testid="product-detail-page"]', timeout=15000)
            rep_tab = vpage.locator('[role="tablist"][aria-label="单品分析维度"] [role="tab"]', has_text="口碑与履约")
            if rep_tab.count() > 0:
                rep_tab.first.click()
                vpage.wait_for_selector('[data-testid="product-rating-dist-card"]', timeout=10000)
                vpage.wait_for_timeout(320)
                rating_check = vpage.evaluate("""() => {
                    const row = document.querySelector('[data-testid="product-nps-rating-row"]');
                    if (!row || row.children.length < 2) return { ok: false, reason: 'missing row' };
                    const lr = row.children[0].getBoundingClientRect();
                    const rr = row.children[1].getBoundingClientRect();
                    const hDiff = Math.round(Math.abs(lr.height - rr.height) * 10) / 10;
                    return { ok: hDiff <= 1, leftH: Math.round(lr.height * 10) / 10, rightH: Math.round(rr.height * 10) / 10, hDiff };
                }""")
                if not rating_check.get("ok"):
                    void_hits.append({"view": "#/products/prod_comp_07(口碑与履约-height)", **rating_check})
                collect_voids("#/products/prod_comp_07(口碑与履约)")
                if vvw == 1440:
                    vpage.locator('[data-testid="product-nps-rating-row"]').screenshot(path=str(shot_dir / "fix_fig7_rating_dist.png"))

            # 4. #/query (default + preset 本品 1★ 公开差评 default-all scrollable themes + focused narrow keywords)
            vpage.goto(f"{base_url}/#/query", wait_until="networkidle")
            vpage.wait_for_selector('[data-testid="query-filter-section"]', timeout=15000)
            collect_voids("#/query(default)")
            check_insets("#/query(default)", '[data-testid="query-default-insights"] > .grid-12')
            qpreset = vpage.locator('[data-testid="query-quick-presets"] button', has_text="1★")
            if qpreset.count() == 0:
                qpreset = vpage.locator('[data-testid="query-quick-presets"] button').first
            qpreset.first.click()
            vpage.wait_for_selector('[data-testid="query-sticky-summary-bar"]', timeout=15000)
            vpage.wait_for_selector('[data-testid="hbar-scroll-list"]', timeout=10000)
            vpage.wait_for_timeout(280)
            exp_check = vpage.evaluate("""() => {
                const grid = document.querySelector('[data-testid="query-4part-answer"]');
                const list = document.querySelector('[data-testid="hbar-scroll-list"]');
                const toggleCount = document.querySelectorAll('[data-testid="query-themes-toggle"]').length;
                if (!grid || !list || grid.children.length < 2) return { ok: false, reason: 'missing grid/list' };
                const lr = grid.children[0].getBoundingClientRect();
                const rr = grid.children[1].getBoundingClientRect();
                const hDiff = Math.round(Math.abs(lr.height - rr.height) * 10) / 10;
                const scrollable = list.scrollHeight > list.clientHeight + 2;
                return {
                    ok: toggleCount === 0 && hDiff <= 1 && rr.height <= 300 && scrollable,
                    toggleCount,
                    leftH: Math.round(lr.height * 10) / 10,
                    rightH: Math.round(rr.height * 10) / 10,
                    hDiff,
                    scrollH: list.scrollHeight,
                    clientH: list.clientHeight,
                    scrollable,
                };
            }""")
            if not exp_check.get("ok"):
                void_hits.append({"view": "#/query(preset-1star)", **exp_check})
            collect_voids("#/query(preset-1star)")
            check_insets("#/query(preset-1star)", '[data-testid="query-4part-answer"]')
            if vvw == 1440:
                vpage.locator('[data-testid="query-4part-answer"]').screenshot(path=str(shot_dir / "fix_fig1_query.png"))

            # Focused narrow keyword queries in a clean page context (2-bar & 4-bar balance + single chart header)
            for narrow_kw in ["烧焦", "破损"]:
                npage = vctx.new_page()
                npage.goto(f"{base_url}/#/query", wait_until="networkidle")
                npage.wait_for_selector('input.query-input--spotlight', timeout=15000)
                qinput = npage.locator('input.query-input--spotlight')
                qinput.fill(narrow_kw)
                qinput.press("Enter")
                npage.wait_for_selector('[data-testid="query-4part-answer"]', timeout=15000)
                npage.wait_for_selector(
                    '[data-testid="query-rating-site-breakdown"], [data-testid="query-rating-site-footer"]',
                    timeout=10000,
                )
                npage.wait_for_timeout(320)
                narrow_check = npage.evaluate("""() => {
                    const grid = document.querySelector('[data-testid="query-4part-answer"]');
                    const leftCard = grid?.children[0];
                    const rightCard = grid?.children[1];
                    const titleEl = rightCard?.querySelector('.query-dist-title-group');
                    const toggleEl = rightCard?.querySelector('.chart-toggle');
                    const bd = rightCard?.querySelector('[data-testid="query-rating-site-breakdown"], [data-testid="query-rating-site-footer"]');
                    if (!leftCard || !rightCard || !titleEl || !toggleEl || !bd) return { ok: false, reason: 'missing element' };
                    const lr = leftCard.getBoundingClientRect();
                    const rr = rightCard.getBoundingClientRect();
                    const tr = titleEl.getBoundingClientRect();
                    const br = toggleEl.getBoundingClientRect();
                    const heightDiff = Math.round(Math.abs(lr.height - rr.height) * 10) / 10;
                    const headerTopDiff = Math.round(Math.abs(tr.top - br.top) * 10) / 10;
                    return {
                        ok: heightDiff <= 1 && headerTopDiff <= 12 && rr.height <= 300,
                        leftH: Math.round(lr.height * 10) / 10,
                        rightH: Math.round(rr.height * 10) / 10,
                        heightDiff,
                        headerTopDiff,
                    };
                }""")
                if not narrow_check.get("ok"):
                    void_hits.append({"view": f"#/query(narrow-{narrow_kw}-header/height)", **narrow_check})
                for hit in npage.evaluate(VOID_AUDIT_JS):
                    hit["view"] = f"#/query(narrow-{narrow_kw})"
                    void_hits.append(hit)
                for bh in npage.evaluate(HINT_ATTACH_JS):
                    bh["view"] = f"#/query(narrow-{narrow_kw})"
                    hint_hits.append(bh)
                n_inset = npage.evaluate(INSET_SYMMETRY_JS, '[data-testid="query-4part-answer"]')
                if n_inset and (n_inset["topDiff"] > 4.0 or n_inset["botDiff"] > 8.0):
                    inset_hits.append({"view": f"#/query(narrow-{narrow_kw})", "sel": '[data-testid="query-4part-answer"]', **n_inset})
                if vvw == 1440:
                    shot_name = "fix_fig5_query_narrow.png" if narrow_kw == "烧焦" else "fix_fig6_query_4bars.png"
                    npage.locator('[data-testid="query-4part-answer"]').screenshot(path=str(shot_dir / shot_name))
                npage.close()

            # 5. #/actions (default + chart table mode + 追加补充说明 open + 1440 zero-void screenshot)
            vpage.goto(f"{base_url}/#/actions", wait_until="networkidle")
            vpage.wait_for_selector('[data-testid="actions-telemetry-strip"]', timeout=15000)
            collect_voids("#/actions(default)")
            if vvw == 1440:
                vpage.screenshot(path=str(shot_dir / "sprint6_actions_zero_void.png"), full_page=False)

            tbl_toggle = vpage.locator('[data-testid="actions-chart-2"] .chart-toggle')
            if tbl_toggle.count() > 0:
                tbl_toggle.first.click()
                vpage.wait_for_selector('[data-testid="actions-chart-2"] .chart-table-scroll', timeout=5000)
                vpage.wait_for_timeout(240)
                tbl_check = vpage.evaluate("""() => {
                    const c1 = document.querySelector('[data-testid="actions-chart-1"]');
                    const c2 = document.querySelector('[data-testid="actions-chart-2"]');
                    const wrap = c2?.querySelector('.table-wrap.chart-table-scroll');
                    const rows = Array.from(c2?.querySelectorAll('.chart-table-scroll tbody tr') || []);
                    if (!c1 || !c2 || !wrap || rows.length === 0) return { ok: false, reason: 'missing elements' };
                    const sh = getComputedStyle(wrap).boxShadow;
                    const maxRowH = Math.max(...rows.map(r => r.getBoundingClientRect().height));
                    const hDiff = Math.round(Math.abs(c1.getBoundingClientRect().height - c2.getBoundingClientRect().height) * 10) / 10;
                    const fitsAll = wrap.scrollHeight <= wrap.clientHeight + 4;
                    return {
                        ok: sh === 'none' && maxRowH <= 34 && hDiff <= 1 && fitsAll,
                        boxShadow: sh,
                        rowCount: rows.length,
                        maxRowH: Math.round(maxRowH * 10) / 10,
                        hDiff,
                        scrollH: wrap.scrollHeight,
                        clientH: wrap.clientHeight,
                        fitsAll,
                    };
                }""")
                if not tbl_check.get("ok"):
                    void_hits.append({"view": "#/actions(chart2-table-mode)", **tbl_check})
                collect_voids("#/actions(chart2-table-mode)")
                if vvw == 1440:
                    c1_box = vpage.locator('[data-testid="actions-chart-1"]').bounding_box()
                    c2_box = vpage.locator('[data-testid="actions-chart-2"]').bounding_box()
                    if c1_box and c2_box:
                        clip = {
                            "x": max(0, c1_box["x"] - 8),
                            "y": max(0, min(c1_box["y"], c2_box["y"]) - 8),
                            "width": (c2_box["x"] + c2_box["width"]) - c1_box["x"] + 16,
                            "height": max(c1_box["height"], c2_box["height"]) + 16,
                        }
                        vpage.screenshot(path=str(shot_dir / "fix_fig9_actions_table_mode.png"), clip=clip)
                tbl_toggle.first.click()
                vpage.wait_for_timeout(160)

            nbtn = vpage.get_by_role("button", name="追加补充说明")
            if nbtn.count() > 0:
                nbtn.first.click()
                collect_voids("#/actions(note-open)")

            # 6. #/reports (reader + workspace)
            vpage.goto(f"{base_url}/#/reports", wait_until="networkidle")
            vpage.wait_for_selector('[data-testid="report-exec-strip"]', timeout=15000)
            collect_voids("#/reports(reader)")
            wbtn = vpage.locator("button", has_text="+ 配置生成")
            if wbtn.count() > 0:
                wbtn.first.click()
                collect_voids("#/reports(workspace)")

            # 7. #/onboarding (default + sample parsed)
            vpage.goto(f"{base_url}/#/onboarding", wait_until="networkidle")
            vpage.wait_for_selector('[data-testid="onboarding-page"]', timeout=15000)
            collect_voids("#/onboarding(default)")
            vpage.locator('[data-testid="onboarding-sample-amazon"]').click()
            vpage.wait_for_selector('[data-testid="onboarding-parsed-preview"]', timeout=10000)
            collect_voids("#/onboarding(parsed)")

            # 8. #/sources (connections, upload, extended)
            vpage.goto(f"{base_url}/#/sources", wait_until="networkidle")
            vpage.wait_for_selector('[data-testid="sources-health-strip"]', timeout=15000)
            collect_voids("#/sources(connections)")
            for st_txt in ["上传 CSV", "扩展能力"]:
                sloc = vpage.locator('.tabs-bar button, .tabs-bar [role="tab"]', has_text=st_txt)
                if sloc.count() > 0:
                    sloc.first.click()
                    collect_voids(f"#/sources({st_txt})")

            runner.record(
                f"[{vtag}] Full-Site Side-by-Side Card Empty-Void Gate (bottomVoid<56 & maxGap<56)",
                len(void_hits) == 0,
                "0 empty-void hits across all 8 routes & sub-views"
                if not void_hits
                else f"VOID HITS ({len(void_hits)}): {json.dumps(void_hits[:4], ensure_ascii=False)}",
            )
            runner.record(
                f"[{vtag}] Site-Wide '!' Hint Attachment & Card Inset Symmetry Gate",
                len(hint_hits) == 0 and len(inset_hits) == 0,
                "0 detached '!' icons & 0 top/bottom inset mismatches"
                if not hint_hits and not inset_hits
                else f"HINT={json.dumps(hint_hits[:3], ensure_ascii=False)} INSET={json.dumps(inset_hits[:3], ensure_ascii=False)}",
            )
            vctx.close()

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
