"""D13 Sage sign-on: launch-ticket exchange, sessions, logout, role mapping and the PRD 3.2 role matrix."""

from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.api.server import VocApiRouter
from backend.core.db import Database
from backend.core.sso import AUDIENCE, ISSUER, SessionTokenStore, SsoConfig, sign_ticket
from backend.run_server import seed_demo_database

SECRET = b"s" * 48


def claims(**over):
    now = int(time.time())
    base = {
        "iss": ISSUER, "aud": AUDIENCE, "iat": now, "exp": now + 60,
        "sub": "user_9f2c1a", "acct": "acct7d1e22", "role": "owner", "jti": f"jti_{time.time_ns()}",
    }
    base.update(over)
    return base


class SageSignOnTest(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        seed_demo_database(self.db)
        self.store = SessionTokenStore(self.db)
        self.router = VocApiRouter(self.db, self.store, sso_config=SsoConfig(secret=SECRET))

    def _exchange(self, ticket):
        return self.router.handle_request("POST", "/api/v1/auth/exchange", headers={}, body={"ticket": ticket})

    def _get(self, token, path):
        return self.router.handle_request("GET", path, headers={"Authorization": f"Bearer {token}"})

    def test_exchange_opens_session_in_own_workspace(self) -> None:
        st, res = self._exchange(sign_ticket(claims(acct_name="暖芽母婴"), SECRET))
        self.assertEqual((st, res["role"]), (200, "admin"))
        st, me = self._get(res["token"], "/api/v1/auth/me")
        self.assertEqual((st, me["role_cn"], me["workspace_id"]), (200, "管理员", "ws_acct7d1e22"))
        self.assertTrue(me["permissions"]["manage_connections"])
        st, ov = self._get(res["token"], "/api/v1/workbench/overview")
        self.assertEqual((st, ov["total_voices"], ov["monitored_products_count"]), (200, 0, 0))
        row = self.db.fetch_one("SELECT token_sha256 FROM auth_sessions WHERE tenant_id = 'acct_acct7d1e22'")
        self.assertNotEqual(row["token_sha256"], res["token"])

    def test_rejects_bad_tickets(self) -> None:
        bad = [
            "", "garbage", "a.b",
            sign_ticket(claims(), b"x" * 48),
            sign_ticket(claims(aud="other-app"), SECRET),
            sign_ticket(claims(iss="evil"), SECRET),
            sign_ticket(claims(exp=int(time.time()) - 1), SECRET),
            sign_ticket(claims(iat=int(time.time()) + 600, exp=int(time.time()) + 660), SECRET),
            sign_ticket(claims(exp=int(time.time()) + 3600), SECRET),
            sign_ticket(claims(role="superuser"), SECRET),
            sign_ticket(claims(acct="../tenant_ws"), SECRET),
        ]
        for ticket in bad:
            st, res = self._exchange(ticket)
            self.assertEqual(st, 401, ticket)
            self.assertIn("login_url", res)
        self.assertIsNone(self.db.fetch_one("SELECT session_id FROM auth_sessions WHERE tenant_id IS NOT NULL"))

    def test_ticket_is_single_use(self) -> None:
        ticket = sign_ticket(claims(), SECRET)
        self.assertEqual(self._exchange(ticket)[0], 200)
        self.assertEqual(self._exchange(ticket)[0], 401)

    def test_logout_revokes_session(self) -> None:
        _, res = self._exchange(sign_ticket(claims(), SECRET))
        st, out = self.router.handle_request("POST", "/api/v1/auth/logout", headers={"Authorization": f"Bearer {res['token']}"})
        self.assertEqual((st, out["session_revoked"]), (200, True))
        st, body = self._get(res["token"], "/api/v1/workbench/overview")
        self.assertEqual((st, body["login_url"]), (401, "/login?next=customer-voice"))

    def test_unauthorized_points_to_configured_login(self) -> None:
        router = VocApiRouter(self.db, self.store, sso_config=SsoConfig(secret=SECRET, login_url="https://sage.example/login"))
        st, body = router.handle_request("GET", "/api/v1/workbench/overview", headers={})
        self.assertEqual((st, body["login_url"]), (401, "https://sage.example/login"))
        st, body = VocApiRouter(self.db, self.store).handle_request("GET", "/api/v1/workbench/overview", headers={})
        self.assertEqual((st, body["login_url"]), (401, "/login?next=customer-voice"))

    def test_expired_session_rejected(self) -> None:
        _, res = self._exchange(sign_ticket(claims(), SECRET))
        self.db.execute("UPDATE auth_sessions SET expires_at = '2000-01-01T00:00:00Z' WHERE tenant_id = 'acct_acct7d1e22'")
        self.assertEqual(self._get(res["token"], "/api/v1/workbench/overview")[0], 401)

    def test_sso_unconfigured_returns_503(self) -> None:
        router = VocApiRouter(self.db, self.store)
        st, _ = router.handle_request("POST", "/api/v1/auth/exchange", headers={}, body={"ticket": "x"})
        self.assertEqual(st, 503)

    def test_same_user_cannot_hop_accounts(self) -> None:
        self.assertEqual(self._exchange(sign_ticket(claims(acct="acct_one11"), SECRET))[0], 200)
        st, res = self._exchange(sign_ticket(claims(acct="acct_two22"), SECRET))
        self.assertEqual((st, res["login_url"]), (403, "/login?next=customer-voice"))

    def test_role_matrix(self) -> None:
        tokens = {}
        for sage_role, sub in (("owner", "u_owner1"), ("member", "u_member1"), ("guest", "u_guest1")):
            _, res = self._exchange(sign_ticket(claims(role=sage_role, sub=sub), SECRET))
            tokens[sage_role] = res["token"]

        def post(who, path, body=None):
            return self.router.handle_request(
                "POST", path, headers={"Authorization": f"Bearer {tokens[who]}"}, body=body or {}
            )[0]

        gen = "/api/v1/workbench/reports/generate"
        self.assertEqual(post("guest", gen, {"template_code": 3}), 403)
        self.assertNotEqual(post("member", gen, {"template_code": 3}), 403)
        handoff = {"product_id": "p_missing", "title": "x", "severity": "P2", "item_type": "improve"}
        self.assertEqual(post("guest", "/api/v1/workbench/actions/handoff", handoff), 403)
        self.assertEqual(post("member", "/api/v1/workbench/actions/handoff", handoff), 404)
        upload = {"dataset_code": "D27", "csv_text": "sku\nX\n"}
        self.assertEqual(post("member", "/api/v1/workbench/uploads", upload), 403)
        self.assertEqual(post("owner", "/api/v1/workbench/uploads", upload), 400)
        self.assertEqual(post("member", "/api/v1/workbench/connections/c1/disconnect", {"delete_data": True}), 403)
        for who in tokens:
            st, _ = self._get(tokens[who], "/api/v1/workbench/products")
            self.assertEqual(st, 200, who)
            self.assertEqual(
                self.router.handle_request("POST", "/api/v1/workbench/query", headers={"Authorization": f"Bearer {tokens[who]}"}, body={})[0],
                200, who,
            )
        self.assertEqual(self._get(tokens["owner"], "/api/v1/internal/metrics")[0], 403)


if __name__ == "__main__":
    unittest.main()
