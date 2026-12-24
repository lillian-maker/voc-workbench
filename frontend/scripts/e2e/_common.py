"""Shared helpers for browser and concurrency E2E acceptance scripts."""

from __future__ import annotations

import os
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Dict, Iterator, Optional, Tuple
from urllib.parse import urlsplit, urlunsplit

REPO_ROOT = Path(__file__).resolve().parents[3]
FRONTEND_DIR = REPO_ROOT / "frontend"
AXE_JS = FRONTEND_DIR / "node_modules" / "axe-core" / "axe.min.js"
DEFAULT_BASE_URL = os.environ.get("VOC_E2E_BASE_URL", "http://localhost:5179").rstrip("/")
DEFAULT_API_URL = os.environ.get("VOC_E2E_API_URL", "http://127.0.0.1:8787").rstrip("/")
DEV_TOKEN = "sage_internal_dev_token"


def ensure_repo_on_path() -> None:
    root_str = str(REPO_ROOT)
    if root_str not in sys.path:
        sys.path.insert(0, root_str)


class CheckRunner:
    """Minimal assertion reporter with consistent PASS/FAIL output."""

    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0

    def check(self, name: str, ok: bool, detail: object = "") -> bool:
        if ok:
            self.passed += 1
            prefix = "PASS "
        else:
            self.failed += 1
            prefix = "FAIL "
        suffix = f"  | {str(detail)[:200]}" if detail else ""
        print(f"{prefix}{name}{suffix}", flush=True)
        return bool(ok)

    def summary(self) -> int:
        print(f"SUMMARY passed={self.passed} failed={self.failed}", flush=True)
        return 1 if self.failed else 0


def rewrite_api_url(request_url: str, target_api_origin: str) -> str:
    req = urlsplit(request_url)
    tgt = urlsplit(target_api_origin)
    return urlunsplit((tgt.scheme, tgt.netloc, req.path, req.query, req.fragment))


def route_api_to(target, api_origin: str, bearer_token: Optional[str] = None) -> None:
    """Forward Playwright **/api/v1/** requests to a specific backend origin."""

    def handler(route) -> None:
        url = rewrite_api_url(route.request.url, api_origin)
        try:
            if bearer_token is not None:
                headers = dict(route.request.headers)
                headers["authorization"] = f"Bearer {bearer_token}"
                resp = route.fetch(url=url, headers=headers)
            else:
                resp = route.fetch(url=url)
            route.fulfill(
                status=resp.status,
                headers=resp.headers,
                body=resp.body(),
            )
        except Exception:
            try:
                route.abort()
            except Exception:
                pass

    target.route("**/api/v1/**", handler)


@contextmanager
def ephemeral_backend(
    *,
    tokens: Optional[Dict[str, Dict[str, str]]] = None,
    use_session_store: bool = False,
    sso_config=None,
    setup_db: Optional[Callable[[object], None]] = None,
) -> Iterator[Tuple[str, Path, object]]:
    """Run an isolated in-process backend on a free localhost port backed by a temp SQLite DB."""
    ensure_repo_on_path()
    from backend.api.server import VocApiRouter, create_http_server
    from backend.core.db import Database
    from backend.core.sso import SessionTokenStore
    from backend.run_server import seed_demo_database

    with tempfile.TemporaryDirectory(prefix="voc_e2e_") as tmpdir:
        db_path = Path(tmpdir) / "e2e.sqlite3"
        db = Database(str(db_path))
        seed_demo_database(db)
        if setup_db is not None:
            setup_db(db)
        token_map = (
            dict(tokens)
            if tokens is not None
            else {
                DEV_TOKEN: {
                    "tenant_id": "tenant_ws",
                    "workspace_id": "ws_main",
                    "user_id": "user_owner",
                    "role": "admin",
                }
            }
        )
        token_store = SessionTokenStore(db, token_map) if use_session_store else token_map
        router = VocApiRouter(db, token_store, sso_config=sso_config)
        srv = create_http_server(router, host="127.0.0.1", port=0)
        port = srv.server_address[1]
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{port}", db_path, db
        finally:
            srv.shutdown()
            srv.server_close()
            thread.join(timeout=5)


def _resolve_control(scope, target):
    if isinstance(target, str):
        return scope.get_by_label(target).first
    return target.first


def sage_select(scope, target, value: str) -> None:
    """Select an option by value on either a custom SageSelect listbox or a native <select>."""
    ctrl = _resolve_control(scope, target)
    if ctrl.get_attribute("aria-haspopup") == "listbox":
        ctrl.click()
        page = getattr(scope, "page", scope)
        opt = page.locator(f'[role="listbox"] [role="option"][data-value="{value}"]').first
        opt.wait_for(state="visible", timeout=5000)
        opt.click()
    else:
        ctrl.select_option(value)


def sage_option_texts(scope, target) -> list[str]:
    """Read all option labels from either a custom SageSelect listbox or a native <select>."""
    ctrl = _resolve_control(scope, target)
    if ctrl.get_attribute("aria-haspopup") == "listbox":
        ctrl.click()
        page = getattr(scope, "page", scope)
        opts = page.locator('[role="listbox"] [role="option"]')
        opts.first.wait_for(state="visible", timeout=5000)
        texts = [t.strip() for t in opts.all_inner_texts()]
        page.keyboard.press("Escape")
        return texts
    return [t.strip() for t in ctrl.locator("option").all_inner_texts()]


def sage_value(scope, target) -> str:
    """Read current selected value from either a custom SageSelect trigger or a native <select>."""
    ctrl = _resolve_control(scope, target)
    if ctrl.get_attribute("aria-haspopup") == "listbox":
        return ctrl.get_attribute("data-value") or ""
    return ctrl.input_value()


def sage_set_checked(locator, want: bool) -> None:
    """Set checked state on either a role=switch button or a SageCheckbox (sr-only input)."""
    el = locator.first
    role = el.get_attribute("role")
    if role == "switch":
        cur = el.get_attribute("aria-checked") == "true"
        if cur != want:
            el.click()
        return
    cur = el.is_checked()
    if cur != want:
        el.evaluate("node => { const lbl = node.closest('label'); if (lbl) lbl.click(); else node.click(); }")
