"""Workspace-facing service for the B4 connectors: Amazon buyer-message relay, eDesk, Amazon Ads.

Routes call these functions; each returns (http_status, body). Credentials exist only as KMS
envelopes in connector_credentials, every stored external id is a per-tenant keyed hash, and
voice text goes through the shared redactor before it touches the database.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Callable, Dict, Mapping, Optional, Sequence, Tuple

from ..core.auth_rbac import write_audit_log
from ..core.db import Database
from . import amazon_ads as ads
from . import edesk
from .amazon_mail_relay import (
    RelayRejected,
    check_mail,
    new_route,
    parse_recipient,
    reduce_mail,
    verify_ingress_signature,
)
from .http_transport import ApiClient, ConnectorAuthError, ConnectorHttpError, Transport, urllib_transport
from .message_text import detect_lang, find_asins
from .oauth_runtime import KmsCipher, LocalEnvelopeKmsCipher, TokenRecord, TokenRefreshLock

CONNECTOR_PLATFORMS = frozenset({"amazon_messages", "edesk", "amazon_ads"})
VOICE_PLATFORMS = {"amazon_messages": "buyer_message", "edesk": "buyer_message"}
MAX_AD_REPORT_POLLS = 40
STATE_TTL_S = 600

_refresh_lock = TokenRefreshLock()

_NOT_CONFIGURED = (503, {"error": "connectors_not_configured", "message": "连接服务暂未开放，请稍后再试"})

# Dev-only fallbacks, mirroring the fixed dev session token: never used when VOC_ENV=production.
_DEV_DEFAULTS = {
    "VOC_KMS_MASTER_KEY": "local-dev-only-kms-master-key-0001",
    "VOC_CONNECTOR_HASH_KEY": "local-dev-only-connector-hash-key-0001",
    "VOC_RELAY_ROUTE_SECRET": "local-dev-only-relay-route-secret-0001",
    "VOC_RELAY_INGRESS_SECRET": "local-dev-only-relay-ingress-secret-0001",
}


@dataclass
class ConnectorConfig:
    cipher: KmsCipher
    hash_key: bytes = field(repr=False)
    relay_route_secret: bytes = field(repr=False)
    relay_ingress_secret: bytes = field(repr=False)
    relay_base_domain: str = "voc.sage.ai"
    ads_client_id: str = ""
    ads_client_secret: str = field(default="", repr=False)
    ads_redirect_uri: str = ""
    transport: Transport = field(default_factory=urllib_transport)
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)
    max_ticket_pages: int = 20

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> Optional["ConnectorConfig"]:
        env = os.environ if env is None else env
        production = env.get("VOC_ENV", "development") == "production"
        values: Dict[str, str] = {}
        for key, dev_value in _DEV_DEFAULTS.items():
            value = env.get(key, "")
            if len(value) < 16 or (production and value in _DEV_DEFAULTS.values()):
                if production:
                    return None
                value = dev_value
            values[key] = value
        return cls(
            cipher=LocalEnvelopeKmsCipher(values["VOC_KMS_MASTER_KEY"]),
            hash_key=values["VOC_CONNECTOR_HASH_KEY"].encode("utf-8"),
            relay_route_secret=values["VOC_RELAY_ROUTE_SECRET"].encode("utf-8"),
            relay_ingress_secret=values["VOC_RELAY_INGRESS_SECRET"].encode("utf-8"),
            relay_base_domain=env.get("VOC_RELAY_BASE_DOMAIN", "voc.sage.ai"),
            ads_client_id=env.get("AMAZON_ADS_CLIENT_ID", ""),
            ads_client_secret=env.get("AMAZON_ADS_CLIENT_SECRET", ""),
            ads_redirect_uri=env.get("AMAZON_ADS_REDIRECT_URI", ""),
        )

    def hasher(self, tenant_id: str) -> Callable[[str, str], str]:
        tenant_key = hmac.new(self.hash_key, b"tenant|" + tenant_id.encode("utf-8"), hashlib.sha256).digest()

        def _hash(kind: str, value: str) -> str:
            return hmac.new(tenant_key, f"{kind}:{value}".encode("utf-8"), hashlib.sha256).hexdigest()[:32]

        return _hash

    def api(self, guard) -> ApiClient:
        return ApiClient(transport=self.transport, guard=guard, sleep=self.sleep)


def _iso(ts: Optional[datetime] = None) -> str:
    return (ts or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _audit(db: Database, tenant_id: str, workspace_id: str, actor: str, action: str, connection_id: str, details: Dict[str, Any], *, actor_type: str = "user") -> None:
    write_audit_log(
        db, tenant_id=tenant_id, workspace_id=workspace_id, actor_id=actor, actor_type=actor_type,
        action=action, resource_type="oauth_connection", resource_id=connection_id, status="allowed", details=details,
    )


# ---------------------------------------------------------------------------
# Shared persistence
# ---------------------------------------------------------------------------


def _create_connection(conn: Any, tenant_id: str, workspace_id: str, platform: str, account: str, scopes: Sequence[str], status: str, now: datetime) -> str:
    connection_id = f"conn_{platform}_{uuid.uuid4().hex[:8]}"
    conn.execute(
        """INSERT INTO oauth_connections(
            connection_id, tenant_id, workspace_id, platform, shop_account_id,
            kms_token_ref, scopes_json, status, last_refreshed_at
        ) VALUES (?,?,?,?,?,?,?,?,?)""",
        (
            connection_id, tenant_id, workspace_id, platform, account,
            f"connector_credentials:{connection_id}" if platform != "amazon_messages" else "none:mail-relay",
            json.dumps(list(scopes)), status, _iso(now) if status == "connected" else None,
        ),
    )
    return connection_id


def _store_credentials(conn: Any, cfg: ConnectorConfig, tenant_id: str, workspace_id: str, connection_id: str, access: str, refresh: Optional[str], expires_at: float, scopes: Sequence[str]) -> None:
    conn.execute(
        """INSERT INTO connector_credentials(
            connection_id, tenant_id, workspace_id, encrypted_access_token, encrypted_refresh_token, expires_at, scopes_json
        ) VALUES (?,?,?,?,?,?,?)
        ON CONFLICT(connection_id) DO UPDATE SET
            encrypted_access_token = excluded.encrypted_access_token,
            encrypted_refresh_token = excluded.encrypted_refresh_token,
            expires_at = excluded.expires_at, updated_at = CURRENT_TIMESTAMP""",
        (
            connection_id, tenant_id, workspace_id, cfg.cipher.encrypt(tenant_id, access),
            cfg.cipher.encrypt(tenant_id, refresh) if refresh else None, float(expires_at), json.dumps(list(scopes)),
        ),
    )


def _load_token(db: Database, tenant_id: str, connection_id: str) -> Optional[TokenRecord]:
    rows = db.tenant_select("connector_credentials", tenant_id=tenant_id, where="connection_id = ?", params=(connection_id,))
    if not rows:
        return None
    r = rows[0]
    return TokenRecord(
        connection_id=connection_id, tenant_id=tenant_id,
        encrypted_access_token=r["encrypted_access_token"], encrypted_refresh_token=r["encrypted_refresh_token"],
        expires_at=float(r["expires_at"]), scopes=tuple(json.loads(r["scopes_json"] or "[]")),
    )


def _get_state(db: Database, tenant_id: str, connection_id: str, stream: str) -> Optional[str]:
    rows = db.tenant_select("connector_sync_state", tenant_id=tenant_id, where="connection_id = ? AND stream = ?", params=(connection_id, stream))
    return rows[0]["cursor_value"] if rows else None


def _set_state(conn: Any, tenant_id: str, workspace_id: str, connection_id: str, stream: str, value: Optional[str]) -> None:
    conn.execute(
        """INSERT INTO connector_sync_state(tenant_id, workspace_id, connection_id, stream, cursor_value, last_synced_at)
           VALUES (?,?,?,?,?,?)
           ON CONFLICT(tenant_id, connection_id, stream) DO UPDATE SET
               cursor_value = excluded.cursor_value, last_synced_at = excluded.last_synced_at""",
        (tenant_id, workspace_id, connection_id, stream, value, _iso()),
    )


class _ProductPicker:
    """Maps a message to a monitored product by ASIN; otherwise the workspace's own product."""

    def __init__(self, db: Database, tenant_id: str, workspace_id: str) -> None:
        products = db.tenant_select("monitored_products", tenant_id=tenant_id, workspace_id=workspace_id)
        self.by_code = {str(p["external_sku_or_asin"]).strip().upper(): p for p in products}
        own = [p for p in products if int(p["is_own_product"]) == 1]
        self.own = own[0] if len(own) == 1 else None

    def pick(self, asins: Sequence[str]) -> Optional[Mapping[str, Any]]:
        for a in asins:
            hit = self.by_code.get(str(a).strip().upper())
            if hit is not None:
                return hit
        return self.own


def _insert_voice(
    conn: Any,
    *,
    tenant_id: str,
    workspace_id: str,
    connection_id: str,
    platform: str,
    stream: str,
    ref_hash: str,
    thread_hash: Optional[str],
    order_hash: Optional[str],
    product: Mapping[str, Any],
    text: str,
    findings: int,
    occurred_at: datetime,
    now: datetime,
) -> bool:
    """Store one redacted voice; False when this connection already stored that message."""
    exists = conn.execute(
        "SELECT 1 FROM connector_records WHERE tenant_id = ? AND connection_id = ? AND stream = ? AND external_ref_hash = ?",
        (tenant_id, connection_id, stream, ref_hash),
    ).fetchone()
    if exists:
        return False
    lang, locale = detect_lang(text)
    voice_id = f"cv_{uuid.uuid4().hex[:16]}"
    conn.execute(
        """INSERT INTO voices(
            voice_id, tenant_id, workspace_id, product_id, source_domain,
            platform, site, country_code, source_lang, locale,
            occurred_at, rating, is_own_product, is_vine,
            content_redacted, translated_zh, translated_en,
            pii_redacted_at, pii_findings_count, dedup_hash
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            voice_id, tenant_id, workspace_id, product["product_id"], VOICE_PLATFORMS[platform],
            platform, product["site"], product["country_code"], lang, locale,
            _iso(occurred_at), None, int(product["is_own_product"]), 0,
            text, text if lang == "zh" else None, text if lang == "en" else None,
            _iso(now), findings, hashlib.sha256(f"{platform}:{text}".encode("utf-8")).hexdigest()[:32],
        ),
    )
    conn.execute(
        """INSERT INTO connector_records(
            record_id, tenant_id, workspace_id, connection_id, connector, stream,
            external_ref_hash, thread_ref_hash, order_ref_hash, voice_id
        ) VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (f"cr_{uuid.uuid4().hex[:16]}", tenant_id, workspace_id, connection_id, platform, stream, ref_hash, thread_hash, order_hash, voice_id),
    )
    return True


def _connection(db: Database, tenant_id: str, workspace_id: str, connection_id: str) -> Optional[Dict[str, Any]]:
    rows = db.tenant_select("oauth_connections", tenant_id=tenant_id, workspace_id=workspace_id, where="connection_id = ?", params=(connection_id,))
    return rows[0] if rows else None


def _mark_synced(conn: Any, tenant_id: str, connection_id: str, now: datetime, status: str = "connected") -> None:
    conn.execute(
        "UPDATE oauth_connections SET status = ?, last_refreshed_at = ?, updated_at = ? WHERE tenant_id = ? AND connection_id = ?",
        (status, _iso(now), _iso(now), tenant_id, connection_id),
    )


def _mark_expired(db: Database, tenant_id: str, connection_id: str) -> None:
    db.execute(
        "UPDATE oauth_connections SET status = 'expired', updated_at = ? WHERE tenant_id = ? AND connection_id = ?",
        (_iso(), tenant_id, connection_id),
    )


def _active_connection_exists(db: Database, tenant_id: str, workspace_id: str, platform: str) -> Optional[Dict[str, Any]]:
    rows = db.tenant_select(
        "oauth_connections", tenant_id=tenant_id, workspace_id=workspace_id,
        where="platform = ? AND status IN ('connected', 'pending_review', 'expired')", params=(platform,),
        order_by="created_at DESC",
    )
    return rows[0] if rows else None


# ---------------------------------------------------------------------------
# Amazon buyer-message relay
# ---------------------------------------------------------------------------


def setup_relay(db: Database, cfg: Optional[ConnectorConfig], tenant_id: str, workspace_id: str, user_id: str, region: Any) -> Tuple[int, Dict[str, Any]]:
    if cfg is None:
        return _NOT_CONFIGURED
    region = str(region or "").strip().lower()
    if region not in ("na", "eu", "fe"):
        return 400, {"error": "bad_request", "message": "region must be na, eu or fe"}
    existing = db.tenant_select(
        "mail_relay_routes", tenant_id=tenant_id, workspace_id=workspace_id,
        where="region = ? AND status = 'active'", params=(region,),
    )
    if existing:
        conn_row = _connection(db, tenant_id, workspace_id, existing[0]["connection_id"])
        return 200, {
            "connection_id": existing[0]["connection_id"], "platform": "amazon_messages", "region": region,
            "inbound_address": existing[0]["inbound_address"], "status": conn_row["status"] if conn_row else "pending_review",
            "created": False,
        }
    route_token, address = new_route(region, cfg.relay_route_secret, cfg.relay_base_domain)
    now = cfg.now()
    with db.transaction() as conn:
        connection_id = _create_connection(conn, tenant_id, workspace_id, "amazon_messages", route_token, ["buyer_messages:forward"], "pending_review", now)
        conn.execute(
            "INSERT INTO mail_relay_routes(route_token, tenant_id, workspace_id, connection_id, region, inbound_address) VALUES (?,?,?,?,?,?)",
            (route_token, tenant_id, workspace_id, connection_id, region, address),
        )
    _audit(db, tenant_id, workspace_id, user_id, "connection.relay_setup", connection_id, {"region": region})
    return 201, {
        "connection_id": connection_id, "platform": "amazon_messages", "region": region,
        "inbound_address": address, "status": "pending_review", "created": True,
    }


def _header(headers: Mapping[str, str], name: str) -> Optional[str]:
    for k, v in headers.items():
        if k.lower() == name.lower():
            return v
    return None


def ingest_relay_mail(db: Database, cfg: Optional[ConnectorConfig], headers: Mapping[str, str], raw_body: bytes, payload: Mapping[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Pre-authentication endpoint called by the SES redaction Lambda, one message per call."""
    if cfg is None:
        return _NOT_CONFIGURED
    if not verify_ingress_signature(
        cfg.relay_ingress_secret, _header(headers, "X-Sage-Relay-Timestamp"), _header(headers, "X-Sage-Relay-Signature"),
        raw_body, cfg.now().timestamp(),
    ):
        return 401, {"accepted": False, "reason": "bad_signature"}
    try:
        check_mail(payload, len(raw_body))
        recipients = payload.get("recipients") or [payload.get("recipient") or ""]
        route_token, _region = parse_recipient(recipients, cfg.relay_route_secret, cfg.relay_base_domain)
    except RelayRejected as exc:
        return exc.status, {"accepted": False, "reason": exc.code}
    route = db.fetch_one("SELECT * FROM mail_relay_routes WHERE route_token = ?", (route_token,))
    if not route or route["status"] != "active":
        return 404, {"accepted": False, "reason": "unknown_recipient"}
    tenant_id, workspace_id, connection_id = route["tenant_id"], route["workspace_id"], route["connection_id"]
    conn_row = _connection(db, tenant_id, workspace_id, connection_id)
    if not conn_row or conn_row["status"] in ("disconnected", "revoked"):
        return 404, {"accepted": False, "reason": "unknown_recipient"}
    try:
        msg = reduce_mail(payload, cfg.hasher(tenant_id))
    except RelayRejected as exc:
        return exc.status, {"accepted": False, "reason": exc.code}
    product = _ProductPicker(db, tenant_id, workspace_id).pick(find_asins(msg.subject_asins_source))
    if product is None:
        return 422, {"accepted": False, "reason": "no_monitored_product"}
    now = cfg.now()
    received = edesk.parse_edesk_time(payload.get("received_at")) or now
    with db.transaction() as conn:
        inserted = _insert_voice(
            conn, tenant_id=tenant_id, workspace_id=workspace_id, connection_id=connection_id,
            platform="amazon_messages", stream="relay", ref_hash=msg.message_ref_hash, thread_hash=msg.buyer_hash,
            order_hash=msg.scrubbed.order_ref_hash, product=product, text=msg.scrubbed.text,
            findings=msg.scrubbed.findings, occurred_at=received, now=now,
        )
        _mark_synced(conn, tenant_id, connection_id, now)
    if conn_row["status"] == "pending_review":
        _audit(db, tenant_id, workspace_id, "mail-relay", "connection.relay_activated", connection_id, {}, actor_type="system")
    return (202 if inserted else 200), {"accepted": True, "duplicate": not inserted}


# ---------------------------------------------------------------------------
# eDesk
# ---------------------------------------------------------------------------


def _edesk_client(cfg: ConnectorConfig, token: str) -> edesk.EdeskClient:
    return edesk.make_client(token, cfg.transport, sleep=cfg.sleep, clock=cfg.clock)


def connect_edesk(db: Database, cfg: Optional[ConnectorConfig], tenant_id: str, workspace_id: str, user_id: str, api_token: Any) -> Tuple[int, Dict[str, Any]]:
    if cfg is None:
        return _NOT_CONFIGURED
    token = str(api_token or "").strip()
    if len(token) < 16 or len(token) > 512 or any(c.isspace() for c in token):
        return 400, {"error": "bad_request", "message": "api_token is required"}
    if _active_connection_exists(db, tenant_id, workspace_id, "edesk"):
        return 409, {"error": "already_connected", "message": "eDesk is already connected; disconnect it first"}
    try:
        channels = _edesk_client(cfg, token).list_channels()
    except ConnectorAuthError:
        return 400, {"error": "invalid_token", "message": "eDesk rejected the token"}
    except ConnectorHttpError:
        return 502, {"error": "platform_unavailable", "message": "eDesk is not reachable right now"}
    webhook_token = secrets.token_urlsafe(24)
    now = cfg.now()
    with db.transaction() as conn:
        connection_id = _create_connection(conn, tenant_id, workspace_id, "edesk", "edesk-account", ["tickets:read", "messages:read"], "connected", now)
        # API tokens do not expire on a schedule; expires_at far ahead keeps TokenRecord semantics.
        _store_credentials(conn, cfg, tenant_id, workspace_id, connection_id, token, None, now.timestamp() + 10 * 365 * 86400, ["read"])
        _set_state(conn, tenant_id, workspace_id, connection_id, "webhook", hashlib.sha256(webhook_token.encode()).hexdigest())
    _audit(db, tenant_id, workspace_id, user_id, "connection.connect", connection_id, {"platform": "edesk", "channels": len(channels)})
    return 201, {
        "connection_id": connection_id, "platform": "edesk", "status": "connected", "channels": len(channels),
        "webhook_path": f"/api/v1/inbound/edesk/{webhook_token}",
    }


def _ingest_ticket(db: Database, cfg: ConnectorConfig, client: edesk.EdeskClient, picker: _ProductPicker, tenant_id: str, workspace_id: str, connection_id: str, ticket: Mapping[str, Any], stats: Dict[str, int]) -> None:
    slim = edesk.slim_ticket(ticket)
    messages = client.ticket_messages(int(slim["id"]))
    hasher = cfg.hasher(tenant_id)
    now = cfg.now()
    with db.transaction() as conn:
        for m in messages:
            voice = edesk.message_to_voice(slim, m, hasher)
            if voice is None:
                stats["skipped"] += 1
                continue
            product = picker.pick(voice.asins)
            if product is None:
                stats["skipped"] += 1
                continue
            stored = _insert_voice(
                conn, tenant_id=tenant_id, workspace_id=workspace_id, connection_id=connection_id,
                platform="edesk", stream="messages", ref_hash=voice.message_ref_hash, thread_hash=voice.ticket_ref_hash,
                order_hash=voice.scrubbed.order_ref_hash, product=product, text=voice.scrubbed.text,
                findings=voice.scrubbed.findings, occurred_at=voice.occurred_at, now=now,
            )
            stats["stored" if stored else "duplicates"] += 1
    stats["tickets"] += 1


def _sync_edesk(db: Database, cfg: ConnectorConfig, tenant_id: str, workspace_id: str, row: Mapping[str, Any]) -> Tuple[int, Dict[str, Any]]:
    connection_id = row["connection_id"]
    record = _load_token(db, tenant_id, connection_id)
    if record is None:
        return 409, {"error": "reauthorize", "message": "Reconnect eDesk"}
    client = _edesk_client(cfg, cfg.cipher.decrypt_str(tenant_id, record.encrypted_access_token))
    picker = _ProductPicker(db, tenant_id, workspace_id)
    run_started = cfg.now()
    watermark = edesk.parse_edesk_time(_get_state(db, tenant_id, connection_id, "tickets_watermark"))
    since = edesk.sync_start(watermark, run_started)
    stats = {"tickets": 0, "stored": 0, "duplicates": 0, "skipped": 0}
    seen: Optional[datetime] = None
    complete = True
    try:
        pages = 0
        for tickets, cursor in client.ticket_pages(since):
            for t in tickets:
                _ingest_ticket(db, cfg, client, picker, tenant_id, workspace_id, connection_id, t, stats)
                updated = edesk.parse_edesk_time(t.get("last_updated_at"))
                if updated and (seen is None or updated > seen):
                    seen = updated
            pages += 1
            if cursor and pages >= cfg.max_ticket_pages:
                complete = False
                break
    except ConnectorAuthError:
        _mark_expired(db, tenant_id, connection_id)
        return 409, {"error": "reauthorize", "message": "eDesk rejected the stored token", **stats}
    except ConnectorHttpError as exc:
        _save_watermark(db, cfg, tenant_id, workspace_id, connection_id, watermark, seen, run_started)
        return 502, {"error": "platform_unavailable", "message": f"eDesk returned {exc.status}", **stats}
    _save_watermark(db, cfg, tenant_id, workspace_id, connection_id, watermark, seen, run_started)
    return 200, {"connection_id": connection_id, "platform": "edesk", "complete": complete, **stats}


def _save_watermark(db: Database, cfg: ConnectorConfig, tenant_id: str, workspace_id: str, connection_id: str, watermark: Optional[datetime], seen: Optional[datetime], run_started: datetime) -> None:
    new_mark = edesk.next_watermark(watermark, seen, run_started)
    with db.transaction() as conn:
        if new_mark is not None:
            _set_state(conn, tenant_id, workspace_id, connection_id, "tickets_watermark", _iso(new_mark))
        _mark_synced(conn, tenant_id, connection_id, cfg.now())


def edesk_webhook(db: Database, cfg: Optional[ConnectorConfig], webhook_token: str, payload: Mapping[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Message-rule push: pulls the named ticket right away; the scheduled sync stays the safety net."""
    if cfg is None:
        return _NOT_CONFIGURED
    digest = hashlib.sha256(str(webhook_token).encode()).hexdigest()
    state = db.fetch_one("SELECT * FROM connector_sync_state WHERE stream = 'webhook' AND cursor_value = ?", (digest,))
    if not state:
        return 404, {"accepted": False}
    tenant_id, workspace_id, connection_id = state["tenant_id"], state["workspace_id"], state["connection_id"]
    row = _connection(db, tenant_id, workspace_id, connection_id)
    if not row or row["status"] != "connected":
        return 404, {"accepted": False}
    nested = payload.get("ticket") if isinstance(payload.get("ticket"), Mapping) else {}
    ticket_id = payload.get("ticket_id") or payload.get("ticketId") or nested.get("id")
    if ticket_id in (None, "") or not str(ticket_id).isdigit():
        status, body = _sync_edesk(db, cfg, tenant_id, workspace_id, row)
        return (202 if status == 200 else status), {"accepted": status == 200, "mode": "incremental"}
    record = _load_token(db, tenant_id, connection_id)
    if record is None:
        return 409, {"accepted": False}
    client = _edesk_client(cfg, cfg.cipher.decrypt_str(tenant_id, record.encrypted_access_token))
    stats = {"tickets": 0, "stored": 0, "duplicates": 0, "skipped": 0}
    try:
        ticket = client.ticket(int(ticket_id))
        _ingest_ticket(db, cfg, client, _ProductPicker(db, tenant_id, workspace_id), tenant_id, workspace_id, connection_id, ticket, stats)
    except ConnectorAuthError:
        _mark_expired(db, tenant_id, connection_id)
        return 409, {"accepted": False}
    except ConnectorHttpError:
        return 502, {"accepted": False}
    return 202, {"accepted": True, "mode": "ticket", "stored": stats["stored"]}


# ---------------------------------------------------------------------------
# Amazon Ads
# ---------------------------------------------------------------------------


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _sign_state(cfg: ConnectorConfig, claims: Mapping[str, Any]) -> str:
    body = _b64(json.dumps(dict(claims), separators=(",", ":"), sort_keys=True).encode("utf-8"))
    sig = _b64(hmac.new(cfg.hash_key, b"ads-state|" + body.encode("ascii"), hashlib.sha256).digest())
    return f"{body}.{sig}"


def _read_state(cfg: ConnectorConfig, state: str) -> Optional[Dict[str, Any]]:
    try:
        body, sig = str(state).split(".", 1)
        expected = _b64(hmac.new(cfg.hash_key, b"ads-state|" + body.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(expected, sig):
            return None
        return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    except (ValueError, UnicodeError):
        return None


def _ads_ready(cfg: Optional[ConnectorConfig]) -> bool:
    return bool(cfg and cfg.ads_client_id and cfg.ads_client_secret and cfg.ads_redirect_uri)


def ads_authorize(cfg: Optional[ConnectorConfig], tenant_id: str, workspace_id: str, user_id: str, region: Any) -> Tuple[int, Dict[str, Any]]:
    if not _ads_ready(cfg):
        return _NOT_CONFIGURED
    region = str(region or "na").strip().lower()
    if region not in ads.API_HOSTS:
        return 400, {"error": "bad_request", "message": "region must be na, eu or fe"}
    state = _sign_state(cfg, {
        "t": tenant_id, "w": workspace_id, "u": user_id, "r": region,
        "exp": int(cfg.now().timestamp()) + STATE_TTL_S, "n": secrets.token_hex(8),
    })
    return 200, {"authorize_url": ads.consent_url(region, cfg.ads_client_id, cfg.ads_redirect_uri, state), "region": region}


def ads_callback(db: Database, cfg: Optional[ConnectorConfig], tenant_id: str, workspace_id: str, user_id: str, code: Any, state: Any) -> Tuple[int, Dict[str, Any]]:
    if not _ads_ready(cfg):
        return _NOT_CONFIGURED
    claims = _read_state(cfg, str(state or ""))
    if not claims or claims.get("t") != tenant_id or claims.get("w") != workspace_id:
        return 400, {"error": "bad_state", "message": "Authorization state does not match this workspace"}
    if int(claims.get("exp") or 0) < int(cfg.now().timestamp()):
        return 400, {"error": "state_expired", "message": "Authorization took too long; start again"}
    if not str(code or "").strip():
        return 400, {"error": "bad_request", "message": "code is required"}
    if _active_connection_exists(db, tenant_id, workspace_id, "amazon_ads"):
        return 409, {"error": "already_connected", "message": "Amazon Ads is already connected; disconnect it first"}
    region = str(claims["r"])
    api = cfg.api(ads.ads_guard())
    try:
        tokens = ads.exchange_code(api, region, str(code).strip(), cfg.ads_client_id, cfg.ads_client_secret, cfg.ads_redirect_uri)
        profiles = ads.list_profiles(api, region, cfg.ads_client_id, tokens.access_token)
    except ConnectorAuthError:
        return 400, {"error": "invalid_grant", "message": "Amazon refused the authorization"}
    except ConnectorHttpError:
        return 502, {"error": "platform_unavailable", "message": "Amazon Ads is not reachable right now"}
    if not tokens.refresh_token:
        return 502, {"error": "platform_unavailable", "message": "Amazon did not return a refresh token"}
    now = cfg.now()
    with db.transaction() as conn:
        connection_id = _create_connection(conn, tenant_id, workspace_id, "amazon_ads", f"amazon-ads-{region}", [ads.SCOPE], "connected", now)
        _store_credentials(conn, cfg, tenant_id, workspace_id, connection_id, tokens.access_token, tokens.refresh_token, now.timestamp() + tokens.expires_in, [ads.SCOPE])
        _set_state(conn, tenant_id, workspace_id, connection_id, "ads_profiles", json.dumps({"region": region, "profiles": profiles}))
    _audit(db, tenant_id, workspace_id, user_id, "connection.connect", connection_id, {"platform": "amazon_ads", "region": region, "profiles": len(profiles)})
    return 201, {"connection_id": connection_id, "platform": "amazon_ads", "status": "connected", "region": region, "profiles": len(profiles)}


def _ads_access_token(db: Database, cfg: ConnectorConfig, api: ApiClient, tenant_id: str, workspace_id: str, connection_id: str, region: str) -> str:
    def _get(cid: str) -> Optional[TokenRecord]:
        return _load_token(db, tenant_id, cid)

    def _refresh(cid: str) -> TokenRecord:
        current = _load_token(db, tenant_id, cid)
        if current is None or not current.encrypted_refresh_token:
            raise ConnectorAuthError(401, "no refresh token")
        fresh = ads.refresh_access(api, region, cfg.cipher.decrypt_str(tenant_id, current.encrypted_refresh_token), cfg.ads_client_id, cfg.ads_client_secret)
        expires = cfg.now().timestamp() + fresh.expires_in
        with db.transaction() as conn:
            _store_credentials(conn, cfg, tenant_id, workspace_id, cid, fresh.access_token, fresh.refresh_token, expires, list(current.scopes))
        return _load_token(db, tenant_id, cid)  # type: ignore[return-value]

    record = _refresh_lock.get_or_refresh(connection_id, _get, _refresh, now_fn=lambda: cfg.now().timestamp())
    return cfg.cipher.decrypt_str(tenant_id, record.encrypted_access_token)


def _upsert_ad_rows(conn: Any, tenant_id: str, workspace_id: str, connection_id: str, profile_id: str, report_id: str, rows: Sequence[Mapping[str, Any]]) -> int:
    n = 0
    for r in rows:
        key = "|".join(str(r[k]) for k in ("ad_product", "report_date", "campaign_id", "ad_group_id", "keyword_id", "search_term_hash"))
        conn.execute(
            """INSERT INTO ad_search_term_rows(
                row_id, tenant_id, workspace_id, connection_id, profile_id, report_id, ad_product, report_date,
                campaign_id, campaign_name, ad_group_id, ad_group_name, keyword_id, keyword_text, match_type, targeting,
                search_term_redacted, search_term_hash, impressions, clicks, cost, purchases, sales, units_sold,
                attribution_window_days, currency
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(tenant_id, connection_id, ad_product, report_date, campaign_id, ad_group_id, keyword_id, search_term_hash)
            DO UPDATE SET impressions = excluded.impressions, clicks = excluded.clicks, cost = excluded.cost,
                purchases = excluded.purchases, sales = excluded.sales, units_sold = excluded.units_sold,
                report_id = excluded.report_id, updated_at = CURRENT_TIMESTAMP""",
            (
                "ast_" + hashlib.sha256(f"{connection_id}|{key}".encode()).hexdigest()[:24], tenant_id, workspace_id,
                connection_id, profile_id, report_id, r["ad_product"], r["report_date"], r["campaign_id"], r["campaign_name"],
                r["ad_group_id"], r["ad_group_name"], r["keyword_id"], r["keyword_text"], r["match_type"], r["targeting"],
                r["search_term_redacted"], r["search_term_hash"], r["impressions"], r["clicks"], r["cost"],
                r["purchases"], r["sales"], r["units_sold"], r["attribution_window_days"], r["currency"],
            ),
        )
        n += 1
    return n


def _sync_ads(db: Database, cfg: ConnectorConfig, tenant_id: str, workspace_id: str, row: Mapping[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """One step per call: poll pending reports, load finished ones, request the next window."""
    if not _ads_ready(cfg):
        return _NOT_CONFIGURED
    connection_id = row["connection_id"]
    meta = json.loads(_get_state(db, tenant_id, connection_id, "ads_profiles") or "{}")
    region, profiles = meta.get("region", "na"), meta.get("profiles") or []
    api = cfg.api(ads.ads_guard())
    stats = {"requested": 0, "pending": 0, "loaded_reports": 0, "rows_loaded": 0, "failed": 0}
    hasher = cfg.hasher(tenant_id)
    today = cfg.now().date()
    try:
        provider = ads.ReportingV3Provider(api, region, cfg.ads_client_id, _ads_access_token(db, cfg, api, tenant_id, workspace_id, connection_id, region))
        for profile in profiles:
            pid = str(profile["profile_id"])
            for spec in ads.REPORT_SPECS.values():
                _step_report(db, cfg, provider, hasher, tenant_id, workspace_id, connection_id, pid, spec, today, stats)
    except ConnectorAuthError:
        _mark_expired(db, tenant_id, connection_id)
        return 409, {"error": "reauthorize", "message": "Amazon Ads authorization expired", **stats}
    except ConnectorHttpError as exc:
        return 502, {"error": "platform_unavailable", "message": f"Amazon Ads returned {exc.status}", **stats}
    with db.transaction() as conn:
        _mark_synced(conn, tenant_id, connection_id, cfg.now())
    return 200, {"connection_id": connection_id, "platform": "amazon_ads", "profiles": len(profiles), **stats}


def _step_report(db: Database, cfg: ConnectorConfig, provider: ads.AdsReportProvider, hasher, tenant_id: str, workspace_id: str, connection_id: str, profile_id: str, spec: ads.ReportSpec, today: date, stats: Dict[str, int]) -> None:
    stream = f"ads:{profile_id}:{spec.report_type}"
    pending = db.tenant_select(
        "ad_report_jobs", tenant_id=tenant_id, workspace_id=workspace_id,
        where="connection_id = ? AND profile_id = ? AND report_type = ? AND status = 'pending'",
        params=(connection_id, profile_id, spec.report_type),
    )
    if pending:
        job = pending[0]
        status, url, reason = provider.status(profile_id, job["report_id"])
        if status == "completed" and url:
            rows = [r for r in (ads.normalize_row(spec, raw, hasher) for raw in provider.rows(url)) if r is not None]
            with db.transaction() as conn:
                loaded = _upsert_ad_rows(conn, tenant_id, workspace_id, connection_id, profile_id, job["report_id"], rows)
                conn.execute(
                    "UPDATE ad_report_jobs SET status = 'completed', rows_loaded = ?, completed_at = ? WHERE tenant_id = ? AND report_id = ?",
                    (loaded, _iso(), tenant_id, job["report_id"]),
                )
                _set_state(conn, tenant_id, workspace_id, connection_id, stream, job["end_date"])
            stats["loaded_reports"] += 1
            stats["rows_loaded"] += loaded
        elif status == "failed" or int(job["poll_attempts"]) + 1 >= MAX_AD_REPORT_POLLS:
            db.execute(
                "UPDATE ad_report_jobs SET status = 'failed', failure_reason = ?, poll_attempts = poll_attempts + 1 WHERE tenant_id = ? AND report_id = ?",
                (reason or "timed_out", tenant_id, job["report_id"]),
            )
            stats["failed"] += 1
        else:
            db.execute("UPDATE ad_report_jobs SET poll_attempts = poll_attempts + 1 WHERE tenant_id = ? AND report_id = ?", (tenant_id, job["report_id"]))
            stats["pending"] += 1
        return
    cursor = _get_state(db, tenant_id, connection_id, stream)
    window = ads.report_window(date.fromisoformat(cursor) if cursor else None, today, spec)
    if window is None:
        return
    start, end = window
    report_id = provider.create(profile_id, spec, start, end)
    with db.transaction() as conn:
        conn.execute(
            """INSERT INTO ad_report_jobs(report_id, tenant_id, workspace_id, connection_id, profile_id, report_type, start_date, end_date)
               VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(report_id) DO NOTHING""",
            (report_id, tenant_id, workspace_id, connection_id, profile_id, spec.report_type, start.isoformat(), end.isoformat()),
        )
    stats["requested"] += 1


# ---------------------------------------------------------------------------
# Manual sync entry
# ---------------------------------------------------------------------------


def sync_connection(db: Database, cfg: Optional[ConnectorConfig], tenant_id: str, workspace_id: str, user_id: str, connection_id: str) -> Tuple[int, Dict[str, Any]]:
    if cfg is None:
        return _NOT_CONFIGURED
    row = _connection(db, tenant_id, workspace_id, connection_id)
    if row is None:
        return 404, {"error": "not_found", "message": f"Connection '{connection_id}' not found"}
    if row["status"] != "connected":
        return 409, {"error": "not_connected", "message": "Connection is not active"}
    if row["platform"] == "edesk":
        status, body = _sync_edesk(db, cfg, tenant_id, workspace_id, row)
    elif row["platform"] == "amazon_ads":
        status, body = _sync_ads(db, cfg, tenant_id, workspace_id, row)
    else:
        return 400, {"error": "push_only", "message": "This source updates itself when new data arrives"}
    _audit(db, tenant_id, workspace_id, user_id, "connection.sync", connection_id, {"platform": row["platform"], "status": status})
    return status, body
