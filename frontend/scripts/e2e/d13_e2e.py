#!/usr/bin/env python3
"""Sage SSO sign-in end-to-end browser check (D13, 19 checks)."""

from __future__ import annotations

import argparse
import json
import secrets
import sys
import time

from playwright.sync_api import sync_playwright

from _common import AXE_JS, CheckRunner, DEFAULT_BASE_URL, ensure_repo_on_path, ephemeral_backend, route_api_to


def run(base_url: str = DEFAULT_BASE_URL) -> int:
    ensure_repo_on_path()
    from backend.core.sso import AUDIENCE, ISSUER, SsoConfig, sign_ticket

    secret = secrets.token_hex(24).encode("utf-8")
    sso_cfg = SsoConfig(secret=secret, login_url="/sage-login?next=customer-voice")

    def make_ticket(**over) -> str:
        now = int(time.time())
        claims = {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "iat": now,
            "exp": now + 60,
            "sub": "u_e2e_" + secrets.token_hex(4),
            "acct": "acctE2E01",
            "role": "owner",
            "jti": "jti_" + secrets.token_hex(8),
            "acct_name": "暖芽母婴",
        }
        claims.update(over)
        return sign_ticket(claims, secret)

    runner = CheckRunner()
    axe_src = AXE_JS.read_text(encoding="utf-8")

    with ephemeral_backend(use_session_store=True, sso_config=sso_cfg) as (sso_origin, _, _):
        with sync_playwright() as p:
            browser = p.chromium.launch()

            def new_ctx():
                ctx = browser.new_context()
                route_api_to(ctx, sso_origin)
                return ctx, ctx.new_page()

            def close_ctx(ctx):
                try:
                    ctx.unroute_all(behavior="ignoreErrors")
                except Exception:
                    pass
                ctx.close()

            # 1. valid ticket
            ctx, pg = new_ctx()
            exch, auths = [], []
            pg.on(
                "request",
                lambda r: exch.append(r.url)
                if r.url.endswith("/auth/exchange")
                else (auths.append(r.headers.get("authorization", "")) if "/api/v1/workbench/" in r.url else None),
            )
            t1 = make_ticket()
            pg.goto(f"{base_url}/#/sso?ticket={t1}")
            pg.wait_for_url("**/#/workbench", timeout=8000)
            pg.wait_for_timeout(1500)
            sess = json.loads(pg.evaluate("sessionStorage.getItem('cv_session')") or "null")
            runner.check("valid ticket -> overview", pg.url.endswith("#/workbench"), pg.url)
            runner.check("exactly one exchange call (StrictMode safe)", len(exch) == 1, str(len(exch)))
            runner.check("session stored, role admin", bool(sess and sess["token"]) and sess["role"] == "admin", str(sess and sess["role"]))
            runner.check(
                "API calls use session token, not dev token",
                bool(auths) and all(a == "Bearer " + sess["token"] for a in auths),
                f"{len(auths)} calls",
            )
            hist = pg.evaluate("window.location.href + '|' + history.length")
            runner.check("ticket removed from address bar", "ticket=" not in hist, hist)
            pg.go_back()
            pg.wait_for_timeout(800)
            runner.check("back button does not re-run sign-in with ticket", "ticket=" not in pg.url, pg.url)

            # 3. logout -> next 401 redirects to login
            pg.goto(f"{base_url}/#/workbench")
            pg.wait_for_timeout(800)
            st = pg.evaluate(
                """async (tok) => (await fetch('/api/v1/auth/logout', {method:'POST', headers:{Authorization:'Bearer '+tok}})).status""",
                sess["token"],
            )
            pg.goto(f"{base_url}/#/products")
            try:
                pg.wait_for_url("**/sage-login?next=customer-voice", timeout=8000)
                ok = True
            except Exception:
                ok = False
            runner.check("revoked session -> any 401 goes to Sage login", ok and st == 200, pg.url)
            runner.check("session cleared after 401", pg.evaluate("sessionStorage.getItem('cv_session')") is None)
            close_ctx(ctx)

            # 2. reused ticket
            ctx, pg = new_ctx()
            pg.goto(f"{base_url}/#/sso?ticket={t1}")
            try:
                pg.wait_for_url("**/sage-login?next=customer-voice", timeout=8000)
                ok = True
            except Exception:
                ok = False
            runner.check("reused ticket -> Sage login", ok, pg.url)
            close_ctx(ctx)

            # 4. forged ticket
            ctx, pg = new_ctx()
            pg.goto(f"{base_url}/#/sso?ticket={t1[:-4]}AAAA")
            try:
                pg.wait_for_url("**/sage-login?next=customer-voice", timeout=8000)
                ok = True
            except Exception:
                ok = False
            runner.check("forged ticket -> Sage login", ok, pg.url)
            close_ctx(ctx)

            # 5. account hop -> 403 screen
            sub = "u_hop_" + secrets.token_hex(4)
            ctx, pg = new_ctx()
            pg.goto(f"{base_url}/#/sso?ticket={make_ticket(sub=sub)}")
            pg.wait_for_url("**/#/workbench", timeout=8000)
            close_ctx(ctx)

            ctx, pg = new_ctx()
            pg.goto(f"{base_url}/#/sso?ticket={make_ticket(sub=sub, acct='acctOTHER2')}")
            pg.wait_for_timeout(1500)
            txt = pg.locator("main").inner_text()
            runner.check(
                "account hop -> forbidden screen",
                "这个 Sage 账号不能进入此工作台" in txt and "ticket=" not in pg.url,
                txt.replace("\n", " ")[:120],
            )
            runner.check("forbidden screen has no top nav", pg.locator("nav").count() == 0)
            pg.get_by_role("button", name="返回 Sage 登录").click()
            try:
                pg.wait_for_url("**/sage-login?next=customer-voice", timeout=8000)
                ok = True
            except Exception:
                ok = False
            runner.check("forbidden 'back to login' uses configured URL", ok, pg.url)
            close_ctx(ctx)

            ctx, pg = new_ctx()
            pg.goto(f"{base_url}/#/sso?ticket={make_ticket(sub=sub, acct='acctOTHER2')}")
            pg.wait_for_timeout(1500)
            pg.add_script_tag(content=axe_src)
            violations = pg.evaluate(
                "async () => (await axe.run(document, {runOnly:{type:'tag', values:['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa']}})).violations.map(x => x.id)"
            )
            runner.check("forbidden screen axe 0 violations", violations == [], str(violations))
            close_ctx(ctx)

            # 6. no ticket
            ctx, pg = new_ctx()
            pg.goto(f"{base_url}/#/sso")
            try:
                pg.wait_for_url("**/sage-login?next=customer-voice", timeout=8000)
                ok = True
            except Exception:
                ok = False
            runner.check("no ticket -> Sage login", ok, pg.url)
            close_ctx(ctx)

            # 7. 503 and 500 screens
            for code, expect in ((503, "登录服务暂未开放"), (500, "登录没有完成")):
                ctx, pg = new_ctx()
                pg.route(
                    "**/api/v1/auth/exchange",
                    (lambda c: lambda route: route.fulfill(status=c, content_type="application/json", body="{}"))(code),
                )
                pg.goto(f"{base_url}/#/sso?ticket={make_ticket()}")
                pg.wait_for_timeout(1500)
                txt = pg.locator("main").inner_text()
                runner.check(f"{code} -> '{expect}' screen", expect in txt, txt.replace("\n", " ")[:100])
                if code == 500:
                    pg.unroute("**/api/v1/auth/exchange")
                    pg.get_by_role("button", name="重试").click()
                    try:
                        pg.wait_for_url("**/#/workbench", timeout=8000)
                        ok = True
                    except Exception:
                        ok = False
                    runner.check("retry after 500 completes sign-in", ok, pg.url)
                close_ctx(ctx)

            # 8. dev mode without session keeps in-page 401 state
            ctx, pg = new_ctx()
            pg.route(
                "**/api/v1/workbench/products",
                lambda r: r.fulfill(
                    status=401,
                    content_type="application/json",
                    body='{"login_url":"/sage-login?next=customer-voice"}',
                ),
            )
            pg.goto(f"{base_url}/#/products")
            pg.wait_for_timeout(1500)
            runner.check(
                "dev token 401 keeps in-page state",
                "#/products" in pg.url and "未授权" in pg.locator("main").inner_text(),
                pg.url,
            )
            close_ctx(ctx)
            browser.close()

    return runner.summary()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Sage SSO end-to-end browser check.")
    parser.add_argument("--base", default=DEFAULT_BASE_URL)
    args = parser.parse_args()
    return run(args.base.rstrip("/"))


if __name__ == "__main__":
    sys.exit(main())
