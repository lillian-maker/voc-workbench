#!/usr/bin/env python3
"""Accessibility and interface-state checks for the customer-voice workbench.

Runs three groups of checks in headless Chromium (Python Playwright):

1. axe-core with WCAG 2.0/2.1/2.2 A + AA rules on 8 routes, once with the API online
   and once with every /api request failing (offline), plus each drawer/dialog opened.
2. Keyboard: skip link, focus moves into each drawer/dialog, Tab / Shift+Tab stay inside,
   Esc closes, focus returns to the trigger; tab-list arrow keys; visible 2px focus ring;
   24x24 minimum target size.
3. Interface states, by intercepting API responses (401 / 403 / 429 / 500 / network error /
   slow response / empty / stale / sample-insufficient / not connected / computing).

Prerequisites: backend on :8787 (cd backend && python3 run_server.py), Vite dev server
(cd frontend && npx vite --port 5179 --strictPort), `pip install playwright` with Chromium,
and `npm i` in frontend (provides node_modules/axe-core).

Usage:
    python3 frontend/scripts/a11y_check.py [--base http://localhost:5179/] [--json /tmp/a11y.json]
Exit code is 1 if any serious/critical axe violation, keyboard check or state check fails.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List

from playwright.sync_api import Page, Route, sync_playwright

FRONTEND = Path(__file__).resolve().parent.parent
AXE_JS = FRONTEND / "node_modules" / "axe-core" / "axe.min.js"
AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]
TOKEN = "sage_internal_dev_token"
RATE_LIMIT_TEXT = "今日查询已达 100 次，明天恢复；生成报告不受影响"


def routes_for(product_id: str) -> List[str]:
    return [
        "#/workbench",
        "#/products",
        f"#/products/{product_id}",
        "#/workbench/new",
        "#/actions",
        "#/reports",
        "#/connectors",
        "#/onboarding",
    ]


class Checker:
    def __init__(self, base: str) -> None:
        self.base = base
        self.results: Dict[str, Any] = {"axe": [], "keyboard": [], "states": []}
        self.failed = False

    # ------------------------------------------------------------------ helpers
    def open(self, page: Page, route: str, settle_ms: int = 1200) -> None:
        # A hash-only goto keeps the SPA alive (and any open dialog); start each check from a fresh load.
        page.goto("about:blank")
        page.goto(self.base + route)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(settle_ms)

    def run_axe(self, page: Page) -> List[Dict[str, Any]]:
        if not page.evaluate("typeof window.axe !== 'undefined'"):
            page.add_script_tag(path=str(AXE_JS))
        res = page.evaluate(
            """async (tags) => {
                const r = await axe.run(document, { runOnly: { type: 'tag', values: tags }, resultTypes: ['violations'] });
                return r.violations.map(v => ({
                    id: v.id, impact: v.impact, help: v.help,
                    nodes: v.nodes.length,
                    targets: v.nodes.slice(0, 3).map(n => n.target.join(' ')),
                }));
            }""",
            AXE_TAGS,
        )
        return res

    def record_axe(self, mode: str, label: str, violations: List[Dict[str, Any]]) -> None:
        serious = [v for v in violations if v["impact"] in ("serious", "critical")]
        if serious:
            self.failed = True
        self.results["axe"].append({"mode": mode, "page": label, "violations": violations})

    def check(self, group: str, name: str, ok: bool, detail: str = "") -> None:
        if not ok:
            self.failed = True
        self.results[group].append({"name": name, "ok": ok, "detail": detail})

    # ------------------------------------------------------------------ axe
    def axe_suite(self, page: Page, mode: str, product_id: str) -> None:
        for route in routes_for(product_id):
            self.open(page, route, 1500)
            self.record_axe(mode, route, self.run_axe(page))
        if mode != "online":
            return
        dialogs = [
            ("#/workbench", "button.card-link-btn", "发现详情抽屉"),
            ("#/workbench", "button[aria-haspopup=dialog]:has-text('Sage App 专家')", "Sage App 专家弹窗"),
            ("#/products", "button.matrix-cell-btn", "矩阵原话弹窗"),
            ("#/connectors", "button:has-text('断开连接')", "断开连接弹窗"),
            ("#/reports", "button:has-text('数据异议申诉')", "申诉弹窗"),
        ]
        for route, selector, label in dialogs:
            self.open(page, route, 1500)
            if route == "#/products" and "matrix-cell" in selector:
                page.get_by_role("tab", name="1+10 竞品矩阵").click()
                page.wait_for_timeout(300)
            trigger = page.locator(selector).first
            if trigger.count() == 0:
                self.results["axe"].append({"mode": mode, "page": f"{route} {label}", "skipped": "触发按钮不存在"})
                continue
            trigger.click()
            page.wait_for_selector("[role=dialog]")
            page.wait_for_timeout(300)
            self.record_axe(mode, f"{route} {label}", self.run_axe(page))
        for route, label in (("#/actions", "效果图·查看数据"), (f"#/products/{product_id}", "星级分布·查看数据")):
            self.open(page, route, 1500)
            if route.startswith("#/products/"):
                page.get_by_role("tab", name="口碑与履约").click()
            toggle = page.locator("button.chart-toggle").first
            toggle.click()
            page.wait_for_timeout(200)
            self.check(
                "keyboard",
                f"{label}：切换为数据表",
                page.locator(".chart-frame table").count() > 0 and toggle.get_attribute("aria-expanded") == "true",
            )
            self.record_axe(mode, f"{route} {label}", self.run_axe(page))

    # ------------------------------------------------------------------ keyboard
    def dialog_keyboard(self, page: Page, route: str, selector: str, label: str) -> None:
        self.open(page, route, 1500)
        if route == "#/products" and "matrix-cell" in selector:
            page.get_by_role("tab", name="1+10 竞品矩阵").click()
            page.wait_for_timeout(300)
        trigger = page.locator(selector).first
        if trigger.count() == 0:
            self.check("keyboard", f"{label}：触发按钮存在", False, selector)
            return
        trigger.focus()
        page.evaluate("document.activeElement.setAttribute('data-a11y-trigger', '1')")
        page.keyboard.press("Enter")
        page.wait_for_selector("[role=dialog]")
        page.wait_for_timeout(200)
        inside = "() => !!document.activeElement && !!document.activeElement.closest('[role=dialog]')"
        self.check("keyboard", f"{label}：打开后焦点进入", page.evaluate(inside))
        escaped = 0
        for _ in range(25):
            page.keyboard.press("Tab")
            if not page.evaluate(inside):
                escaped += 1
        for _ in range(25):
            page.keyboard.press("Shift+Tab")
            if not page.evaluate(inside):
                escaped += 1
        self.check("keyboard", f"{label}：Tab/Shift+Tab 50 次不逃逸", escaped == 0, f"逃逸 {escaped} 次")
        page.keyboard.press("Escape")
        page.wait_for_timeout(200)
        self.check("keyboard", f"{label}：Esc 关闭", page.locator("[role=dialog]").count() == 0)
        returned = page.evaluate("() => document.activeElement && document.activeElement.getAttribute('data-a11y-trigger') === '1'")
        self.check("keyboard", f"{label}：关闭后焦点回到触发按钮", bool(returned))

    def keyboard_suite(self, page: Page, product_id: str) -> None:
        self.open(page, "#/workbench", 1500)
        page.keyboard.press("Tab")
        first = page.evaluate("() => document.activeElement.textContent.trim()")
        self.check("keyboard", "首个 Tab 落在“跳到主内容”", first == "跳到主内容", first)
        page.keyboard.press("Enter")
        self.check("keyboard", "跳到主内容后焦点在 main", page.evaluate("() => document.activeElement.id") == "main-content")

        page.keyboard.press("Tab")
        ring = page.evaluate(
            """() => { const s = getComputedStyle(document.activeElement);
                       return { w: s.outlineWidth, st: s.outlineStyle, c: s.outlineColor }; }"""
        )
        self.check(
            "keyboard",
            "键盘焦点显示 2px 主色实线焦点环",
            ring["w"] == "2px" and ring["st"] == "solid" and ring["c"] in ("rgb(57, 99, 151)", "rgb(29, 78, 216)"),
            json.dumps(ring),
        )

        order = page.evaluate(
            """() => { const out = []; const els = [...document.querySelectorAll('a[href],button:not([disabled]),input:not([disabled]),select,textarea,[tabindex]:not([tabindex="-1"])')]
                       .filter(e => e.offsetParent !== null && !e.classList.contains('skip-link'));
                       let prevTop = -1, inversions = 0;
                       for (const e of els) { const r = e.getBoundingClientRect(); const top = Math.round(r.top + window.scrollY);
                         if (top < prevTop - 40 && !e.closest('aside')) inversions += 1; prevTop = top; }
                       return { count: els.length, inversions }; }"""
        )
        self.check("keyboard", "总览页 Tab 顺序与视觉顺序一致（主栏内无上跳）", order["inversions"] == 0, json.dumps(order))

        self.dialog_keyboard(page, "#/workbench", "button.card-link-btn", "发现详情抽屉")
        self.dialog_keyboard(page, "#/workbench", "button[aria-haspopup=dialog]:has-text('Sage App 专家')", "Sage App 专家弹窗")
        self.dialog_keyboard(page, "#/products", "button.matrix-cell-btn", "矩阵原话弹窗")
        self.dialog_keyboard(page, "#/connectors", "button:has-text('断开连接')", "断开连接弹窗")
        self.open(page, "#/reports", 1500)
        if page.locator("button:has-text('数据异议申诉')").count():
            self.dialog_keyboard(page, "#/reports", "button:has-text('数据异议申诉')", "申诉弹窗")
        else:
            self.results["keyboard"].append({"name": "申诉弹窗", "ok": True, "detail": "跳过：当前没有已生成的报告"})

        self.open(page, f"#/products/{product_id}", 1500)
        page.get_by_role("tab", name="健康与问题诊断").focus()
        page.keyboard.press("ArrowRight")
        sel = page.evaluate("() => [document.activeElement.textContent, document.activeElement.getAttribute('aria-selected')]")
        self.check("keyboard", "单品页签：方向键切换并移动焦点", sel == ["卖点与竞品对比", "true"], json.dumps(sel, ensure_ascii=False))

        small_all: List[str] = []
        for route in routes_for(product_id):
            self.open(page, route, 1500)
            small = page.evaluate(
                """() => [...document.querySelectorAll('button, a[href], input, select, [role=tab]')]
                    .filter(e => e.offsetParent !== null && !e.classList.contains('skip-link'))
                    .map(e => {
                        const targetEl = (e.classList.contains('sr-only') && e.closest('label')) ? e.closest('label') : e;
                        const r = targetEl.getBoundingClientRect();
                        return { t: (e.textContent || e.getAttribute('aria-label') || e.tagName).trim().slice(0, 20), w: r.width, h: r.height };
                    })
                    .filter(x => x.w < 24 || x.h < 24)"""
            )
            small_all += [f"{route} {s['t']} {s['w']:.0f}x{s['h']:.0f}" for s in small]
        self.check("keyboard", "全部可点击目标 ≥ 24×24", not small_all, "; ".join(small_all[:10]))

    # ------------------------------------------------------------------ states
    def with_route(self, page: Page, pattern: str, handler: Callable[[Route], None], fn: Callable[[], None]) -> None:
        page.route(pattern, handler)
        try:
            fn()
        finally:
            page.unroute(pattern)

    def state_present(self, page: Page, name: str, state: str, texts: List[str], timeout: int = 4000) -> None:
        loc = page.locator(f"[data-state={state}]").first
        try:
            loc.wait_for(timeout=timeout)
            content = loc.inner_text()
            missing = [t for t in texts if t not in content]
            self.check("states", name, not missing, f"缺少文案：{missing}" if missing else content.replace("\n", " ")[:90])
        except Exception as exc:  # noqa: BLE001 - report any lookup failure as a failed check
            self.check("states", name, False, f"未出现 data-state={state}: {exc.__class__.__name__}")

    def states_suite(self, page: Page, product_id: str) -> None:
        def status(code: int, body: Dict[str, Any]) -> Callable[[Route], None]:
            return lambda route: route.fulfill(status=code, content_type="application/json", body=json.dumps(body))

        products = "**/api/v1/workbench/products"
        cases = [
            (401, "unauthorized", ["未授权", "需要重新授权", "去授权"]),
            (403, "forbidden", ["无权限", "暂无权限", "向管理员申请"]),
            (500, "error", ["读取失败", "这不代表没有数据", "重试"]),
            (429, "rate_limited", ["已达今日上限", RATE_LIMIT_TEXT]),
        ]
        for code, state, texts in cases:
            self.with_route(
                page, products, status(code, {"error": "x"}),
                lambda: self.open(page, "#/products", 800),
            )
            self.state_present(page, f"商品页 HTTP {code} → {state}", state, texts)
            if code == 500:
                self.check("states", "商品页 HTTP 500 不显示空列表", page.locator("[data-state=empty]").count() == 0)

        self.with_route(page, products, lambda r: r.abort("connectionrefused"), lambda: self.open(page, "#/products", 800))
        self.state_present(page, "商品页 网络失败 → error", "error", ["读取失败", "暂时连不上服务"])

        def assertive_text() -> str:
            return page.locator("[data-testid=live-assertive]").inner_text()

        self.with_route(page, products, status(401, {}), lambda: self.open(page, "#/products", 800))
        self.check("states", "401 状态通过 aria-live 播报", "未授权" in assertive_text(), assertive_text())

        self.with_route(page, "**/api/v1/workbench/query", status(429, {"error": "quota_exceeded", "daily_limit": 100}),
                        lambda: (self.open(page, "#/workbench/new", 800), page.click("button:has-text('立即查数')"), page.wait_for_timeout(800)))
        self.state_present(page, "查数 HTTP 429 → 已达今日上限", "rate_limited", ["已达今日上限", RATE_LIMIT_TEXT, "生成报告"])
        self.with_route(page, "**/api/v1/workbench/query", status(403, {}),
                        lambda: (self.open(page, "#/workbench/new", 800), page.click("button:has-text('立即查数')"), page.wait_for_timeout(800)))
        self.state_present(page, "查数 HTTP 403 → 无权限", "forbidden", ["向管理员申请"])

        def slow(route: Route) -> None:
            page.wait_for_timeout(4200)
            route.continue_()

        page.route(products, slow)
        page.goto(self.base + "#/products")
        page.wait_for_timeout(500)
        self.check("states", "加载中显示骨架屏", page.locator("[data-state=loading] .skeleton").count() > 0)
        page.wait_for_timeout(3000)
        slow_text = page.locator("[data-testid=state-slow]").first
        self.check("states", "加载超过 3 秒显示“正在计算”", slow_text.count() > 0 and "正在计算" in slow_text.inner_text())
        page.wait_for_timeout(1500)
        page.unroute(products)

        def empty_products(route: Route) -> None:
            resp = route.fetch()
            data = resp.json()
            data["own_products"], data["competitor_products"] = [], []
            route.fulfill(response=resp, json=data)

        self.with_route(page, products, empty_products, lambda: self.open(page, "#/products", 800))
        self.state_present(page, "商品为空 → 空态 + 下一步按钮", "empty", ["还没有监测商品", "去添加商品"])

        def stale(route: Route) -> None:
            resp = route.fetch()
            data = resp.json()
            data["data_freshness"] = {
                "updated_at": "2026-12-01T00:00:00Z", "age_hours": 96.0, "stale_after_hours": 48, "is_stale": True,
                "stale_sources": [{"platform": "shopify", "name_cn": "Shopify 独立站", "last_refreshed_at": "2026-12-01T00:00:00Z", "age_hours": 96.0}],
            }
            route.fulfill(response=resp, json=data)

        self.with_route(page, "**/api/v1/workbench/overview*", stale, lambda: self.open(page, "#/workbench", 800))
        self.state_present(page, "数据超过 48 小时 → 过期条", "stale", ["数据过期", "4 天前", "立即更新（不扣费）"])

        def insufficient(route: Route) -> None:
            resp = route.fetch()
            data = resp.json()
            row = data["matrix"]["rows"][0]
            tid = data["matrix"]["dimensions"][0]["theme_id"]
            quote = {"voice_id": "v_x", "lang": "en", "lang_cn": "英语", "rating": 2, "original": "Lid leaks.", "zh": "盖子漏。",
                     "occurred_at": "2026-12-01", "source_domain": "review", "platform": "amazon", "theme_name": "密封"}
            row["cells"][tid] = {"samples": 1, "empty_reason": "样本不足（1 条）", "insufficient": True, "quotes": [quote]}
            route.fulfill(response=resp, json=data)

        self.with_route(page, products, insufficient, lambda: self.open(page, "#/products", 800))
        page.get_by_role("tab", name="1+10 竞品矩阵").click()
        page.wait_for_timeout(300)
        cell = page.locator("button.matrix-cell-insufficient").first
        self.check("states", "样本不足格：降级显示 + 原话入口", cell.count() > 0 and "样本不足" in cell.inner_text() and "看原话" in cell.inner_text())
        if cell.count():
            cell.click()
            page.wait_for_selector("[role=dialog]")
            self.check("states", "样本不足格：弹窗显示原话且不计算占比", "不计算占比" in page.locator("[role=dialog]").inner_text())
            page.keyboard.press("Escape")

        self.open(page, f"#/products/{product_id}", 1200)
        page.get_by_role("tab", name="口碑与履约").click()
        self.state_present(page, "物流矩阵 → 未接入（不写 0）", "not_connected", ["未接入", "去连接"])

        def slow_generate(route: Route) -> None:
            page.wait_for_timeout(2500)
            route.fulfill(status=500, content_type="application/json", body="{}")

        page.route("**/api/v1/workbench/reports/generate", slow_generate)
        self.open(page, "#/reports?new=1", 800)
        page.click("button:has-text('确认规划并生成报告')")
        self.state_present(page, "生成报告 → 计算中（已处理/总数）", "computing", ["计算中", "已处理 0 / 1"], timeout=2000)
        page.wait_for_timeout(2600)
        page.unroute("**/api/v1/workbench/reports/generate")

        def onboarding_collecting(route: Route) -> None:
            resp = route.fetch()
            data = resp.json()
            data["setup_stage"] = "collecting"
            data["ready_products"] = 3
            data["total_products"] = 4
            if data.get("first_batch"):
                data["first_batch"][-1]["voice_count"] = 0
                data["first_batch"][-1]["status"] = "collecting"
            route.fulfill(response=resp, json=data)

        self.with_route(page, "**/api/v1/workbench/onboarding", onboarding_collecting, lambda: self.open(page, "#/onboarding", 800))
        self.state_present(page, "冷启动建档 → 计算中（已处理/总数）", "computing", ["已处理 3 / 4"])

        self.with_route(page, "**/api/v1/workbench/reports", status(500, {}), lambda: self.open(page, "#/reports", 800))
        self.state_present(page, "报告列表 500 → 错误条", "error", ["读取失败", "重试"])
        self.check("states", "报告列表 500 不冒充“未生成”", page.locator("text=未生成").count() == 0)

        self.with_route(page, "**/api/v1/workbench/uploads", status(500, {}), lambda: self.open(page, "#/connectors", 800))
        self.state_present(page, "上传记录 500 → 区块错误（不显示“还没有上传过文件”）", "error", ["上传记录读取失败"])
        self.check("states", "部分数据：上传记录失败时平台列表照常显示", page.locator("text=Shopify").count() > 0)

        def hang(route: Route) -> None:
            page.wait_for_timeout(21500)
            try:
                route.continue_()
            except Exception:  # noqa: BLE001 - the page already aborted this request
                pass

        page.route(products, hang)
        page.goto("about:blank")
        page.goto(self.base + "#/products")
        self.state_present(page, "请求超过 20 秒 → 超时（不冒充空）", "error", ["已超时", "读取超时", "这不代表没有数据"], timeout=26000)
        page.unroute(products)

        self.open(page, "#/workbench", 800)
        page.context.set_offline(True)
        try:
            self.state_present(page, "断网 → 顶部离线条", "error", ["已离线", "网络已断开"], timeout=3000)
            page.get_by_role("navigation", name="主导航").get_by_role("button", name="商品").click()
            page.wait_for_timeout(800)
            self.check(
                "states",
                "断网后读取 → 离线文案（不冒充空）",
                page.locator("text=设备已离线").count() > 0 and page.locator("[data-state=empty]").count() == 0,
            )
        finally:
            page.context.set_offline(False)
        page.wait_for_timeout(300)
        self.check("states", "恢复网络 → 离线条消失", page.locator(".offline-banner").count() == 0)

        self.open(page, "#/workbench", 1200)
        page.locator("button.card-link-btn:has-text('核验并交给专家')").first.click()
        page.wait_for_selector("[role=dialog]")
        page.locator("[role=dialog] [data-testid='drawer-next-handoff-btn']").click()
        page.wait_for_selector("[role=dialog] [data-testid='drawer-confirm-handoff-btn']")
        page.locator("[role=dialog] [data-testid='drawer-confirm-handoff-btn']").click()
        try:
            page.locator(".toast[role=status]").wait_for(timeout=4000)
            toast = page.locator(".toast[role=status]").inner_text()
            self.check("states", "交接成功 → 状态提示（role=status）", "已打包交给" in toast or "已交给" in toast, toast[:60])
        except Exception as exc:  # noqa: BLE001
            self.check("states", "交接成功 → 状态提示（role=status）", False, exc.__class__.__name__)

        self.open(page, "#/onboarding", 800)
        self.check(
            "states",
            "首次使用 → 冷启动引导页",
            page.locator("h1").count() > 0 and page.get_by_label("粘贴本品商品链接或 Amazon ASIN").count() == 1,
        )

    # ------------------------------------------------------------------ main
    def run(self) -> int:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1400, "height": 1000})
            page = ctx.new_page()
            errors: List[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(self.base)
            pid = page.evaluate(
                """async (t) => { try { const r = await fetch('/api/v1/workbench/products', { headers: { Authorization: 'Bearer ' + t } });
                    const d = await r.json(); return d.own_products[0].product_id; } catch { return 'prod_ws_01'; } }""",
                TOKEN,
            )
            # The appeal dialog only exists once a report is generated.
            page.evaluate(
                """async (t) => { const h = { Authorization: 'Bearer ' + t, 'Content-Type': 'application/json' };
                    const r = await (await fetch('/api/v1/workbench/reports', { headers: h })).json();
                    if (!r.reports || r.reports.length === 0)
                        await fetch('/api/v1/workbench/reports/generate', { method: 'POST', headers: h, body: JSON.stringify({ template_code: 1, tier: '标准' }) }); }""",
                TOKEN,
            )
            self.axe_suite(page, "online", pid)
            self.keyboard_suite(page, pid)
            self.states_suite(page, pid)

            offline = ctx.new_page()
            offline.route("**/api/**", lambda r: r.abort("connectionrefused"))
            self.axe_suite(offline, "offline", pid)
            browser.close()
            if errors:
                self.check("states", "页面无 JS 运行错误", False, "; ".join(errors[:5]))
        return 1 if self.failed else 0

    def report(self) -> None:
        print("== axe-core（WCAG 2.0/2.1/2.2 A+AA）==")
        for item in self.results["axe"]:
            if "skipped" in item:
                print(f"  [{item['mode']:7}] {item['page']:<40} 跳过：{item['skipped']}")
                continue
            vs = item["violations"]
            summary = ", ".join(f"{v['id']}({v['impact']},{v['nodes']})" for v in vs) or "0 违规"
            print(f"  [{item['mode']:7}] {item['page']:<40} {len(vs)} 项：{summary}")
        for group, title in (("keyboard", "键盘与目标尺寸"), ("states", "十种界面状态")):
            print(f"== {title} ==")
            for c in self.results[group]:
                print(f"  {'通过' if c['ok'] else '失败'}  {c['name']}  {c['detail']}")
        print("RESULT:", "FAILED" if self.failed else "PASSED")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:5179/")
    ap.add_argument("--json", help="write full results to this path")
    args = ap.parse_args()
    if not AXE_JS.exists():
        print(f"axe-core not found at {AXE_JS}; run `npm i` in frontend/", file=sys.stderr)
        return 2
    checker = Checker(args.base)
    code = checker.run()
    checker.report()
    if args.json:
        Path(args.json).write_text(json.dumps(checker.results, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
