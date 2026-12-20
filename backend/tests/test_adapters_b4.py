"""B4 connectors: Amazon buyer-message relay, eDesk puller, Amazon Ads search terms.

All platform traffic is replayed from in-memory fixtures; no test reaches a real API.
"""

from __future__ import annotations

import gzip
import json
import re
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlsplit

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.api.server import VocApiRouter
from backend.connectors import amazon_ads as ads
from backend.connectors.amazon_mail_relay import address_for, sign_ingress
from backend.connectors.b4_service import ConnectorConfig
from backend.connectors.edesk import next_watermark, sync_start
from backend.connectors.http_transport import ApiClient, HttpResponse, ReadOnlyGuard, ReadOnlyViolation
from backend.connectors.oauth_runtime import LocalEnvelopeKmsCipher
from backend.core.db import Database
from backend.core.pii import assert_zero_pii
from backend.run_server import seed_demo_database

NOW = datetime(2026, 12, 15, 12, 0, 0, tzinfo=timezone.utc)
OWN_ASIN = "B0WS000001"
BUYER_ALIAS = "q7h2k9xyz3@marketplace.amazon.com"
ORDER_ID = "113-4567890-1234567"
EDESK_TOKEN = "edesk-token-for-tests-0123456789"


class FakeTransport:
    """Routes (method, host+path) to handlers and records every call."""

    def __init__(self) -> None:
        self.routes: List[Tuple[str, re.Pattern, Callable[..., HttpResponse]]] = []
        self.calls: List[Tuple[str, str, Dict[str, str], Optional[bytes]]] = []

    def on(self, method: str, pattern: str, handler: Callable[..., HttpResponse]) -> None:
        self.routes.insert(0, (method, re.compile(pattern), handler))

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, dict(headers), body))
        parts = urlsplit(url)
        target = f"{parts.hostname}{parts.path}"
        for m, pat, handler in self.routes:
            if m == method and pat.fullmatch(target):
                return handler(url=url, headers=headers, body=body, query=parse_qs(parts.query))
        return HttpResponse(404, b"{}")


def jresp(obj: Any, status: int = 200, headers: Optional[Dict[str, str]] = None) -> HttpResponse:
    return HttpResponse(status, json.dumps(obj).encode("utf-8"), headers or {})


class B4Base(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        seed_demo_database(self.db)
        self.http = FakeTransport()
        self.sleeps: List[float] = []
        self.now = NOW
        self.cfg = ConnectorConfig(
            cipher=LocalEnvelopeKmsCipher("unit-test-master-key-000000"),
            hash_key=b"unit-test-hash-key-0000000000",
            relay_route_secret=b"unit-test-route-secret-000000",
            relay_ingress_secret=b"unit-test-ingress-secret-0000",
            ads_client_id="amzn1.application-oa2-client.unittest",
            ads_client_secret="client-secret-for-unit-tests",
            ads_redirect_uri="https://workbench.example.test/ads/callback",
            transport=self.http,
            sleep=self.sleeps.append,
            clock=lambda: 0.0,
            now=lambda: self.now,
        )
        sessions = {
            "admin": {"tenant_id": "tenant_ws", "workspace_id": "ws_main", "user_id": "user_owner", "role": "admin"},
            "viewer": {"tenant_id": "tenant_ws", "workspace_id": "ws_main", "user_id": "user_v", "role": "viewer"},
            "other": {"tenant_id": "tenant_other", "workspace_id": "ws_x", "user_id": "u", "role": "admin"},
        }
        self.router = VocApiRouter(self.db, sessions, connector_config=self.cfg)
        self.bare = VocApiRouter(self.db, sessions)

    def req(self, method, path, body=None, who="admin", router=None):
        return (router or self.router).handle_request(method, path, headers={"Authorization": f"Bearer {who}"}, body=body)

    def count(self, sql, params=()):
        return self.db.fetch_one(sql, params)["n"]

    def platform(self, name):
        _, res = self.req("GET", "/api/v1/workbench/connections")
        return next(p for p in res["platforms"] if p["platform"] == name)

    def all_text(self) -> str:
        """Every value in every table, to prove raw identifiers never landed anywhere."""
        out = []
        for (table,) in self.db.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
            for row in self.db.conn.execute(f"SELECT * FROM {table}").fetchall():
                out.append(" ".join(str(v) for v in tuple(row)))
        return "\n".join(out)


class MailRelayTest(B4Base):
    def _setup(self, region="na"):
        st, res = self.req("POST", "/api/v1/workbench/connections/amazon-messages/relay", {"region": region})
        self.assertIn(st, (200, 201))
        return res

    def _mail(self, address, **over):
        mail = {
            "recipients": [address],
            "from": f"Jane Buyer <{BUYER_ALIAS}>",
            "auth": {"spf": "PASS", "dkim": "PASS", "dmarc": "PASS"},
            "size_bytes": 4200,
            "message_id": "<0100018c-abc@email.amazonses.com>",
            "received_at": "2026-12-14T08:30:00Z",
            "subject": f"Inquiry from Amazon customer Jane (Order: {ORDER_ID})",
            "text": (
                "------------- Message: -------------\n"
                f"Hi, the lid on my warmer (ASIN {OWN_ASIN}) leaks after a week. Order {ORDER_ID}.\n"
                "Call me at 415-555-0199 or write jane.doe@example.com.\n"
                "Thanks, Jane\n"
                "------------- End message -------------\n"
                "To respond to this customer, please reply to this e-mail or visit your seller account."
            ),
            "attachments": [],
        }
        mail.update(over)
        return mail

    def _post(self, mail, *, ts=None, secret=None, router=None):
        raw = json.dumps(mail).encode("utf-8")
        ts = int(self.now.timestamp()) if ts is None else ts
        sig = sign_ingress(secret or self.cfg.relay_ingress_secret, ts, raw)
        return (router or self.router).handle_request(
            "POST", "/api/v1/inbound/amazon-relay",
            headers={"X-Sage-Relay-Timestamp": str(ts), "X-Sage-Relay-Signature": sig},
            body=mail, raw_body=raw,
        )

    def test_setup_issues_signed_regional_address(self) -> None:
        res = self._setup("eu")
        self.assertRegex(res["inbound_address"], r"^amz-eu-[a-z0-9]{8}-[a-f0-9]{8}@inbound-eu\.voc\.sage\.ai$")
        self.assertEqual(res["status"], "pending_review")
        again = self._setup("eu")
        self.assertEqual(again["inbound_address"], res["inbound_address"])
        self.assertFalse(again["created"])
        card = self.platform("amazon_messages")
        self.assertEqual(card["state_cn"], "等待首封邮件")
        self.assertEqual(card["connection"]["inbound_address"], res["inbound_address"])
        events = self.count("SELECT COUNT(*) AS n FROM product_events WHERE event_name = 'wb_connector_oauth' AND props_json LIKE '%connect%' AND props_json LIKE '%amazon_messages%'")
        self.assertEqual(events, 1)

    def test_setup_guards(self) -> None:
        path = "/api/v1/workbench/connections/amazon-messages/relay"
        self.assertEqual(self.req("POST", path, {"region": "na"}, who="viewer")[0], 403)
        self.assertEqual(self.req("POST", path, {"region": "mars"})[0], 400)
        self.assertEqual(self.req("POST", path, {"region": "na"}, router=self.bare)[0], 503)

    def test_mail_becomes_one_redacted_voice(self) -> None:
        address = self._setup()["inbound_address"]
        before = self.count("SELECT COUNT(*) AS n FROM voices")
        st, res = self._post(self._mail(address))
        self.assertEqual((st, res["accepted"], res["duplicate"]), (202, True, False))
        voice = self.db.fetch_one("SELECT * FROM voices WHERE platform = 'amazon_messages'")
        self.assertEqual(voice["source_domain"], "buyer_message")
        self.assertIn("lid on my warmer", voice["content_redacted"])
        self.assertNotIn("To respond to this customer", voice["content_redacted"])
        assert_zero_pii(voice["content_redacted"])
        record = self.db.fetch_one("SELECT * FROM connector_records WHERE voice_id = ?", (voice["voice_id"],))
        self.assertRegex(record["thread_ref_hash"], r"^[0-9a-f]{32}$")
        self.assertRegex(record["order_ref_hash"], r"^[0-9a-f]{32}$")
        dump = self.all_text()
        for raw in (BUYER_ALIAS, ORDER_ID, "jane.doe@example.com", "415-555-0199", "0100018c-abc"):
            self.assertNotIn(raw, dump)
        self.assertEqual(self.count("SELECT COUNT(*) AS n FROM voices"), before + 1)
        card = self.platform("amazon_messages")
        self.assertEqual((card["state_cn"], card["owned_records"]), ("已连接", 1))
        # Replays of the same message are idempotent.
        st, res = self._post(self._mail(address))
        self.assertEqual((st, res["duplicate"]), (200, True))
        self.assertEqual(self.count("SELECT COUNT(*) AS n FROM voices"), before + 1)

    def test_same_buyer_threads_share_a_hash(self) -> None:
        address = self._setup()["inbound_address"]
        self._post(self._mail(address))
        self._post(self._mail(address, message_id="<second@email.amazonses.com>", text="Still leaking, please help."))
        hashes = {r["thread_ref_hash"] for r in self.db.fetch_all("SELECT thread_ref_hash FROM connector_records WHERE connector = 'amazon_messages'")}
        self.assertEqual(len(hashes), 1)

    def test_rejections(self) -> None:
        address = self._setup()["inbound_address"]
        forged = address.replace(address.split("-")[3][:8], "00000000")
        cases = [
            (self._post(self._mail(address), secret=b"wrong-secret-wrong-secret"), 401, "bad_signature"),
            (self._post(self._mail(address), ts=int(self.now.timestamp()) - 900), 401, "bad_signature"),
            (self._post(self._mail(forged)), 404, "unknown_recipient"),
            (self._post(self._mail(address, auth={"spf": "PASS", "dkim": "FAIL", "dmarc": "PASS"})), 422, "auth_failed"),
            (self._post(self._mail(address, **{"from": "someone@gmail.com"})), 422, "sender_not_allowed"),
            (self._post(self._mail(address, attachments=[{"filename": "invoice.pdf.exe", "size": 10}])), 422, "executable_attachment"),
            (self._post(self._mail(address, size_bytes=11 * 1024 * 1024)), 413, "too_large"),
            (self._post(self._mail(address), router=self.bare), 503, None),
        ]
        for (st, res), want_st, reason in cases:
            self.assertEqual(st, want_st, res)
            if reason:
                self.assertEqual(res["reason"], reason)
        self.assertEqual(self.count("SELECT COUNT(*) AS n FROM voices WHERE platform = 'amazon_messages'"), 0)

    def test_disconnect_revokes_address_and_purges_only_relay_voices(self) -> None:
        res = self._setup()
        self._post(self._mail(res["inbound_address"]))
        shopify_before = self.count("SELECT COUNT(*) AS n FROM voices WHERE platform = 'shopify'")
        st, out = self.req("POST", f"/api/v1/workbench/connections/{res['connection_id']}/disconnect", {"delete_data": True})
        self.assertEqual((st, out["purged_records"]), (200, 1))
        self.assertEqual(self.count("SELECT COUNT(*) AS n FROM voices WHERE platform = 'amazon_messages'"), 0)
        self.assertEqual(self.count("SELECT COUNT(*) AS n FROM connector_records"), 0)
        self.assertEqual(self.count("SELECT COUNT(*) AS n FROM voices WHERE platform = 'shopify'"), shopify_before)
        route = self.db.fetch_one("SELECT status FROM mail_relay_routes WHERE connection_id = ?", (res["connection_id"],))
        self.assertEqual(route["status"], "revoked")
        st, out = self._post(self._mail(res["inbound_address"], message_id="<after@x>"))
        self.assertEqual((st, out["reason"]), (404, "unknown_recipient"))

    def test_counts_stay_consistent_across_pages(self) -> None:
        self._post(self._mail(self._setup()["inbound_address"]))
        _, ov = self.req("GET", "/api/v1/workbench/overview")
        _, conns = self.req("GET", "/api/v1/workbench/connections")
        self.assertEqual(ov["own_voices_count"], sum(p["owned_records"] + p["public_reviews"] for p in conns["platforms"]))

    def test_address_signature_is_tenant_independent_of_guessing(self) -> None:
        token = "amz-na-abcd1234"
        self.assertNotEqual(address_for(token, b"k1-k1-k1-k1-k1-k1", "voc.sage.ai"), address_for(token, b"k2-k2-k2-k2-k2-k2", "voc.sage.ai"))


def _ticket(tid: int, updated: str, **extra) -> Dict[str, Any]:
    t = {"id": tid, "type": "ProductQuery", "channel_id": 7, "status": "Open", "external_order_id": ORDER_ID,
         "last_updated_at": updated, "marketplace_product_ids": [OWN_ASIN], "owner_name": "Agent Smith",
         "contact": {"full_name": "Jane Buyer", "email": "jane@example.com"}}
    t.update(extra)
    return t


def _messages(tid: int) -> List[Dict[str, Any]]:
    return [
        {"id": tid * 10 + 1, "direction": "Incoming", "created_at": 1765700000,
         "body": f"<p>Hello, the seal ring on order {ORDER_ID} cracked.</p><p>My phone is +1 415 555 0199</p>", "from_consumer_id": 99},
        {"id": tid * 10 + 2, "direction": "Outgoing", "created_at": 1765703600, "body": "<p>Sorry to hear that!</p>"},
        {"id": tid * 10 + 3, "direction": "Other", "created_at": 1765703700, "body": "Internal note: send replacement"},
    ]


class EdeskTest(B4Base):
    def _wire(self, *, future_ticket=False):
        pages = {
            None: ([_ticket(1, "2026-12-14 09:00:00"), _ticket(2, "2026-12-14 10:00:00")], "cur-2"),
            "cur-2": ([_ticket(3, "2026-12-20 10:00:00" if future_ticket else "2026-12-14 11:00:00")], None),
        }
        self.ticket_queries: List[Dict[str, List[str]]] = []

        def tickets(query, **_):
            self.ticket_queries.append(query)
            data, nxt = pages[(query.get("cursor") or [None])[0]]
            return jresp({"data": data, "paginator": {"nextCursor": nxt}})

        def messages(url, query, **_):
            tid = int(url.split("/tickets/")[1].split("/")[0])
            page = int(query.get("page", ["1"])[0])
            return jresp({"data": _messages(tid) if page == 1 else [], "paginator": {"totalItemsCount": 3}})

        self.http.on("GET", r"api\.edesk\.com/v1/channels", lambda **_: jresp({"data": [{"id": 7, "type": "amazon"}]}))
        self.http.on("GET", r"api\.edesk\.com/v1/tickets", tickets)
        self.http.on("GET", r"api\.edesk\.com/v1/tickets/\d+/messages", messages)
        self.http.on("GET", r"api\.edesk\.com/v1/tickets/\d+", lambda url, **_: jresp({"data": _ticket(int(url.split("/tickets/")[1].split("?")[0]), "2026-12-15 11:00:00")}))

    def _connect(self):
        st, res = self.req("POST", "/api/v1/workbench/connections/edesk", {"api_token": EDESK_TOKEN})
        self.assertEqual(st, 201, res)
        return res

    def test_connect_validates_and_encrypts_token(self) -> None:
        self._wire()
        res = self._connect()
        self.assertEqual(res["channels"], 1)
        self.assertNotIn(EDESK_TOKEN, self.all_text())
        self.assertEqual(self.http.calls[0][2]["Authorization"], f"Bearer {EDESK_TOKEN}")
        self.assertEqual(self.req("POST", "/api/v1/workbench/connections/edesk", {"api_token": EDESK_TOKEN})[0], 409)

    def test_connect_rejects_bad_token(self) -> None:
        self.http.on("GET", r"api\.edesk\.com/v1/channels", lambda **_: jresp({"error": "no"}, 401))
        st, res = self.req("POST", "/api/v1/workbench/connections/edesk", {"api_token": EDESK_TOKEN})
        self.assertEqual((st, res["error"]), (400, "invalid_token"))
        self.assertEqual(self.req("POST", "/api/v1/workbench/connections/edesk", {"api_token": "short"})[0], 400)
        self.assertEqual(self.count("SELECT COUNT(*) AS n FROM oauth_connections WHERE platform = 'edesk'"), 0)

    def test_sync_stores_only_customer_messages_read_only(self) -> None:
        self._wire()
        cid = self._connect()["connection_id"]
        st, res = self.req("POST", f"/api/v1/workbench/connections/{cid}/sync")
        self.assertEqual(st, 200, res)
        self.assertEqual((res["tickets"], res["stored"], res["complete"]), (3, 3, True))
        voices = self.db.fetch_all("SELECT * FROM voices WHERE platform = 'edesk'")
        self.assertEqual(len(voices), 3)
        for v in voices:
            self.assertIn("seal ring", v["content_redacted"])
            assert_zero_pii(v["content_redacted"])
        dump = self.all_text()
        for raw in (ORDER_ID, "Jane Buyer", "jane@example.com", "Agent Smith", "Sorry to hear", "Internal note"):
            self.assertNotIn(raw, dump)
        self.assertTrue(all(m == "GET" for m, *_ in self.http.calls))
        first = self.ticket_queries[0]
        self.assertEqual((first["order_by"], first["order_direction"]), (["last_updated_at"], ["asc"]))
        self.assertEqual(first["include"], ["marketplace_product_ids"])
        self.assertEqual(self.ticket_queries[1]["cursor"], ["cur-2"])
        card = self.platform("edesk")
        self.assertEqual((card["state_cn"], card["owned_records"]), ("已连接", 3))

    def test_watermark_capped_at_run_start_and_rerun_overlaps(self) -> None:
        self._wire(future_ticket=True)
        cid = self._connect()["connection_id"]
        self.req("POST", f"/api/v1/workbench/connections/{cid}/sync")
        mark = self.db.fetch_one("SELECT cursor_value FROM connector_sync_state WHERE connection_id = ? AND stream = 'tickets_watermark'", (cid,))
        self.assertEqual(mark["cursor_value"], "2026-12-15T12:00:00Z")
        self.ticket_queries.clear()
        st, res = self.req("POST", f"/api/v1/workbench/connections/{cid}/sync")
        self.assertEqual((st, res["stored"], res["duplicates"]), (200, 0, 3))
        self.assertEqual(self.ticket_queries[0]["filter_last_updated_at_gte"], ["2026-12-15T11:55:00Z"])

    def test_page_limit_saves_progress(self) -> None:
        self._wire()
        self.cfg.max_ticket_pages = 1
        cid = self._connect()["connection_id"]
        st, res = self.req("POST", f"/api/v1/workbench/connections/{cid}/sync")
        self.assertEqual((st, res["complete"], res["tickets"]), (200, False, 2))
        mark = self.db.fetch_one("SELECT cursor_value FROM connector_sync_state WHERE connection_id = ? AND stream = 'tickets_watermark'", (cid,))
        self.assertEqual(mark["cursor_value"], "2026-12-14T10:00:00Z")

    def test_429_backs_off_with_retry_after(self) -> None:
        self._wire()
        cid = self._connect()["connection_id"]
        hits = {"n": 0}
        original = next(h for m, p, h in self.http.routes if p.pattern == r"api\.edesk\.com/v1/tickets")

        def flaky(**kw):
            hits["n"] += 1
            return jresp({}, 429, {"Retry-After": "3"}) if hits["n"] == 1 else original(**kw)

        self.http.on("GET", r"api\.edesk\.com/v1/tickets", flaky)
        st, res = self.req("POST", f"/api/v1/workbench/connections/{cid}/sync")
        self.assertEqual((st, res["stored"]), (200, 3))
        self.assertIn(3.0, self.sleeps)

    def test_revoked_token_marks_connection_expired(self) -> None:
        self._wire()
        cid = self._connect()["connection_id"]
        self.http.on("GET", r"api\.edesk\.com/v1/tickets", lambda **_: jresp({}, 401))
        st, res = self.req("POST", f"/api/v1/workbench/connections/{cid}/sync")
        self.assertEqual((st, res["error"]), (409, "reauthorize"))
        self.assertEqual(self.platform("edesk")["state_cn"], "授权已过期")

    def test_webhook_pulls_named_ticket(self) -> None:
        self._wire()
        res = self._connect()
        st, out = self.router.handle_request("POST", res["webhook_path"], headers={}, body={"ticket_id": 42})
        self.assertEqual((st, out["stored"]), (202, 1))
        self.assertEqual(self.router.handle_request("POST", "/api/v1/inbound/edesk/not-a-token", headers={}, body={"ticket_id": 42})[0], 404)

    def test_sync_guards(self) -> None:
        self._wire()
        cid = self._connect()["connection_id"]
        self.assertEqual(self.req("POST", f"/api/v1/workbench/connections/{cid}/sync", who="viewer")[0], 403)
        self.assertEqual(self.req("POST", f"/api/v1/workbench/connections/{cid}/sync", who="other")[0], 404)
        self.assertEqual(self.req("POST", "/api/v1/workbench/connections/conn_shopify/sync")[0], 400)

    def test_read_only_guard_blocks_writes(self) -> None:
        api = ApiClient(transport=self.http, guard=ReadOnlyGuard(), sleep=self.sleeps.append)
        with self.assertRaises(ReadOnlyViolation):
            api.request("POST", "https://api.edesk.com/v1/messages", {}, b"{}")
        self.assertEqual(self.http.calls, [])

    def test_watermark_helpers(self) -> None:
        start = NOW
        self.assertEqual(next_watermark(None, NOW + timedelta(days=1), start), start)
        self.assertEqual(sync_start(start, start), start - timedelta(minutes=5))
        self.assertEqual(sync_start(None, start), start - timedelta(days=90))


class AmazonAdsTest(B4Base):
    def _wire(self):
        self.reports: Dict[str, Dict[str, Any]] = {}
        self.token_calls: List[Dict[str, List[str]]] = []

        def token(body, **_):
            form = parse_qs(body.decode())
            self.token_calls.append(form)
            return jresp({"access_token": f"Atza|access-{len(self.token_calls)}", "refresh_token": "Atzr|refresh-1", "expires_in": 3600})

        def create(body, headers, **_):
            spec = json.loads(body)
            rid = f"rep-{len(self.reports) + 1:04d}-abcdef"
            self.reports[rid] = {"spec": spec, "polls": 0, "scope": headers.get("Amazon-Advertising-API-Scope")}
            return jresp({"reportId": rid, "status": "PENDING"})

        def status(url, **_):
            rid = url.rsplit("/", 1)[1]
            rep = self.reports[rid]
            rep["polls"] += 1
            if rep["polls"] < 2:
                return jresp({"reportId": rid, "status": "PROCESSING"})
            return jresp({"reportId": rid, "status": "COMPLETED", "url": f"https://offline-report-storage.s3.amazonaws.com/{rid}.json.gz"})

        def download(url, **_):
            rid = url.rsplit("/", 1)[1].split(".")[0]
            product = self.reports[rid]["spec"]["configuration"]["adProduct"]
            rows = [
                {"date": "2026-12-10", "campaignId": 11, "campaignName": "Warmer SP", "adGroupId": 21, "adGroupName": "Core",
                 "keywordId": 31, "keyword": "bottle warmer", "keywordText": "bottle warmer", "matchType": "BROAD",
                 "searchTerm": "bottle warmer for breast milk", "impressions": 900, "clicks": 30, "cost": 21.5,
                 "purchases7d": 3, "sales7d": 89.97, "unitsSoldClicks7d": 3, "purchases": 2, "sales": 59.98, "unitsSold": 2,
                 "campaignBudgetCurrencyCode": "USD"},
                {"date": "2026-12-11", "campaignId": 11, "adGroupId": 21, "keywordId": 32, "matchType": "EXACT",
                 "searchTerm": "warmer jane.doe@example.com", "impressions": 10, "clicks": 1, "cost": 0.9},
                {"date": "2026-12-11", "campaignId": 11, "adGroupId": 21, "searchTerm": "*", "impressions": 5, "clicks": 1, "cost": 0.4},
                {"date": "2026-12-11", "campaignId": 11, "searchTerm": "missing ad group"},
            ]
            if product == "SPONSORED_BRANDS":
                rows = rows[:1]
            return HttpResponse(200, gzip.compress(json.dumps(rows).encode("utf-8")))

        self.http.on("POST", r"api\.amazon\.com/auth/o2/token", token)
        self.http.on("GET", r"advertising-api\.amazon\.com/v2/profiles", lambda **_: jresp([
            {"profileId": 3001, "countryCode": "US", "currencyCode": "USD", "accountInfo": {"type": "seller", "name": "WarmSprout Store", "id": "A1"}},
            {"profileId": 3002, "countryCode": "US", "currencyCode": "USD", "accountInfo": {"type": "agency", "name": "Agency"}},
        ]))
        self.http.on("POST", r"advertising-api\.amazon\.com/reporting/reports", create)
        self.http.on("GET", r"advertising-api\.amazon\.com/reporting/reports/[\w-]+", status)
        self.http.on("GET", r"offline-report-storage\.s3\.amazonaws\.com/.+", download)

    def _connect(self):
        self._wire()
        st, res = self.req("POST", "/api/v1/workbench/connections/amazon-ads/authorize", {"region": "na"})
        self.assertEqual(st, 200)
        state = parse_qs(urlsplit(res["authorize_url"]).query)["state"][0]
        st, res = self.req("POST", "/api/v1/workbench/connections/amazon-ads/callback", {"code": "ANauthcode", "state": state})
        self.assertEqual(st, 201, res)
        return res["connection_id"]

    def test_authorize_url_and_state_checks(self) -> None:
        self._wire()
        st, res = self.req("POST", "/api/v1/workbench/connections/amazon-ads/authorize", {"region": "na"})
        q = parse_qs(urlsplit(res["authorize_url"]).query)
        self.assertTrue(res["authorize_url"].startswith("https://www.amazon.com/ap/oa?"))
        self.assertEqual((q["scope"], q["client_id"], q["response_type"]), ([ads.SCOPE], [self.cfg.ads_client_id], ["code"]))
        cb = "/api/v1/workbench/connections/amazon-ads/callback"
        self.assertEqual(self.req("POST", cb, {"code": "x", "state": q["state"][0] + "x"})[0], 400)
        self.assertEqual(self.req("POST", cb, {"code": "x", "state": q["state"][0]}, who="other")[0], 400)
        self.now = NOW + timedelta(minutes=11)
        self.assertEqual(self.req("POST", cb, {"code": "x", "state": q["state"][0]})[1]["error"], "state_expired")
        self.assertEqual(self.req("POST", "/api/v1/workbench/connections/amazon-ads/authorize", {"region": "na"}, router=self.bare)[0], 503)

    def test_callback_stores_only_profile_ids_and_encrypted_tokens(self) -> None:
        cid = self._connect()
        dump = self.all_text()
        for raw in ("Atzr|refresh-1", "Atza|access-1", "WarmSprout Store", "ANauthcode"):
            self.assertNotIn(raw, dump)
        meta = json.loads(self.db.fetch_one("SELECT cursor_value FROM connector_sync_state WHERE connection_id = ? AND stream = 'ads_profiles'", (cid,))["cursor_value"])
        self.assertEqual([p["profile_id"] for p in meta["profiles"]], ["3001"])
        self.assertEqual(self.platform("amazon_ads")["state_cn"], "已连接")

    def test_report_cycle_loads_redacted_search_terms(self) -> None:
        cid = self._connect()
        path = f"/api/v1/workbench/connections/{cid}/sync"
        st, res = self.req("POST", path)
        self.assertEqual((st, res["requested"]), (200, 2))
        for rep in self.reports.values():
            start, end = date.fromisoformat(rep["spec"]["startDate"]), date.fromisoformat(rep["spec"]["endDate"])
            self.assertEqual((end - start).days + 1, 31)
            self.assertEqual(end, NOW.date() - timedelta(days=1))
            self.assertEqual(rep["scope"], "3001")
            self.assertEqual(rep["spec"]["configuration"]["format"], "GZIP_JSON")
        create_call = next(c for c in self.http.calls if c[0] == "POST" and "/reporting/reports" in c[1])
        self.assertEqual(create_call[2]["Content-Type"], "application/vnd.createasyncreportrequest.v3+json")
        st, res = self.req("POST", path)
        self.assertEqual((res["pending"], res["rows_loaded"]), (2, 0))
        st, res = self.req("POST", path)
        self.assertEqual((res["loaded_reports"], res["rows_loaded"]), (2, 4))
        rows = self.db.fetch_all("SELECT * FROM ad_search_term_rows ORDER BY ad_product, report_date, keyword_id")
        terms = {r["search_term_redacted"] for r in rows}
        self.assertIn("bottle warmer for breast milk", terms)
        self.assertIn("*", terms)
        self.assertIn("warmer [邮箱]", terms)
        self.assertNotIn("jane.doe@example.com", self.all_text())
        sb = next(r for r in rows if r["ad_product"] == "SPONSORED_BRANDS")
        self.assertEqual((sb["purchases"], sb["attribution_window_days"]), (2, 14))
        sp = next(r for r in rows if r["ad_product"] == "SPONSORED_PRODUCTS" and r["keyword_id"] == "31")
        self.assertEqual((sp["purchases"], sp["attribution_window_days"]), (3, 7))
        self.assertEqual(self.platform("amazon_ads")["structured_rows"], 4)
        # Up to date: nothing new to request until another day passes.
        st, res = self.req("POST", path)
        self.assertEqual((res["requested"], res["pending"]), (0, 0))
        self.now = NOW + timedelta(days=1)
        st, res = self.req("POST", path)
        self.assertEqual(res["requested"], 2)
        newest = max(self.reports.values(), key=lambda r: r["spec"]["startDate"])
        self.assertEqual((newest["spec"]["startDate"], newest["spec"]["endDate"]), ("2026-12-15", "2026-12-15"))

    def test_expired_access_token_refreshes_once(self) -> None:
        cid = self._connect()
        self.db.execute("UPDATE connector_credentials SET expires_at = 0 WHERE connection_id = ?", (cid,))
        self.req("POST", f"/api/v1/workbench/connections/{cid}/sync")
        grants = [c["grant_type"][0] for c in self.token_calls]
        self.assertEqual(grants, ["authorization_code", "refresh_token"])
        create_call = next(c for c in self.http.calls if c[0] == "POST" and "/reporting/reports" in c[1])
        self.assertEqual(create_call[2]["Authorization"], "Bearer Atza|access-2")

    def test_duplicate_report_reuses_existing_id(self) -> None:
        cid = self._connect()
        self.http.on("POST", r"advertising-api\.amazon\.com/reporting/reports",
                     lambda **_: jresp({"code": "425", "detail": "The Request is a duplicate of : 9f0e1d2c-dup-0001"}, 425))
        self.req("POST", f"/api/v1/workbench/connections/{cid}/sync")
        ids = {r["report_id"] for r in self.db.fetch_all("SELECT report_id FROM ad_report_jobs")}
        self.assertEqual(ids, {"9f0e1d2c-dup-0001"})

    def test_disconnect_deletes_ad_rows_and_cancels_jobs(self) -> None:
        cid = self._connect()
        path = f"/api/v1/workbench/connections/{cid}/sync"
        for _ in range(3):
            self.req("POST", path)
        self.now = NOW + timedelta(days=1)
        self.req("POST", path)
        st, res = self.req("POST", f"/api/v1/workbench/connections/{cid}/disconnect", {"delete_data": True})
        self.assertEqual((st, res["purged_records"]), (200, 4))
        self.assertEqual(self.count("SELECT COUNT(*) AS n FROM ad_search_term_rows"), 0)
        self.assertEqual(self.count("SELECT COUNT(*) AS n FROM connector_credentials"), 0)

    def test_disconnect_retain_keeps_rows_but_cancels_pending(self) -> None:
        cid = self._connect()
        path = f"/api/v1/workbench/connections/{cid}/sync"
        for _ in range(3):
            self.req("POST", path)
        self.now = NOW + timedelta(days=1)
        self.req("POST", path)
        self.req("POST", f"/api/v1/workbench/connections/{cid}/disconnect", {"delete_data": False})
        self.assertEqual(self.count("SELECT COUNT(*) AS n FROM ad_search_term_rows"), 4)
        self.assertEqual(self.count("SELECT COUNT(*) AS n FROM ad_report_jobs WHERE status = 'pending'"), 0)
        self.assertEqual(self.count("SELECT COUNT(*) AS n FROM ad_report_jobs WHERE status = 'cancelled'"), 2)

    def test_report_window_rules(self) -> None:
        sp = ads.REPORT_SPECS["spSearchTerm"]
        today = date(2026, 12, 15)
        self.assertEqual(ads.report_window(None, today, sp), (date(2026, 11, 14), date(2026, 12, 14)))
        self.assertIsNone(ads.report_window(date(2026, 12, 14), today, sp))
        start, end = ads.report_window(date(2026, 1, 1), today, sp)
        self.assertEqual(start, today - timedelta(days=64))
        self.assertEqual((end - start).days, 30)


if __name__ == "__main__":
    unittest.main()
