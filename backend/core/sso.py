"""Sage account single sign-on (D13).

Sage issues a short-lived launch ticket after its own login; the workbench verifies it once and
opens its own session. Ticket format: base64url(JSON claims) + "." + base64url(HMAC-SHA256).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Mapping, Optional, Tuple

from .db import Database

AUDIENCE = "customer-voice-workbench"
ISSUER = "sage"
# Sage account roles -> workbench roles (PRD 3.2 matrix). Guests of a Sage workspace only read.
ROLE_MAP = {"owner": "admin", "billing_admin": "operator", "member": "operator", "guest": "viewer"}
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,64}$")


class TicketError(ValueError):
    pass


@dataclass(frozen=True)
class SsoConfig:
    secret: bytes
    max_ticket_age_s: int = 120
    clock_skew_s: int = 30
    session_ttl_hours: int = 12
    login_url: str = "/login?next=customer-voice"

    @classmethod
    def from_env(cls) -> Optional["SsoConfig"]:
        secret = os.environ.get("SAGE_WORKBENCH_SSO_SECRET", "")
        if len(secret) < 32:
            return None
        return cls(
            secret=secret.encode("utf-8"),
            login_url=os.environ.get("SAGE_LOGIN_URL", cls.login_url),
        )


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign_ticket(claims: Mapping[str, Any], secret: bytes) -> str:
    """Reference signer; Sage's backend implements the same contract."""
    body = _b64(json.dumps(dict(claims), separators=(",", ":"), sort_keys=True).encode("utf-8"))
    sig = _b64(hmac.new(secret, body.encode("ascii"), hashlib.sha256).digest())
    return f"{body}.{sig}"


def verify_ticket(ticket: str, cfg: SsoConfig, now: Optional[datetime] = None) -> Dict[str, Any]:
    now_ts = int((now or datetime.now(timezone.utc)).timestamp())
    try:
        body, sig = str(ticket).split(".", 1)
        expected = hmac.new(cfg.secret, body.encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _unb64(sig)):
            raise TicketError("bad signature")
        claims = json.loads(_unb64(body))
    except TicketError:
        raise
    except (ValueError, UnicodeError, json.JSONDecodeError) as exc:
        raise TicketError("malformed ticket") from exc
    if not isinstance(claims, dict):
        raise TicketError("malformed ticket")
    if claims.get("iss") != ISSUER or claims.get("aud") != AUDIENCE:
        raise TicketError("wrong issuer or audience")
    iat, exp = claims.get("iat"), claims.get("exp")
    if not isinstance(iat, int) or not isinstance(exp, int):
        raise TicketError("missing iat/exp")
    if iat > now_ts + cfg.clock_skew_s or exp < now_ts or exp - iat > cfg.max_ticket_age_s:
        raise TicketError("expired or not yet valid")
    for key in ("sub", "acct", "jti"):
        if not isinstance(claims.get(key), str) or not _ID_RE.match(claims[key]):
            raise TicketError(f"invalid {key}")
    if claims.get("role") not in ROLE_MAP:
        raise TicketError("invalid role")
    return claims


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def exchange_ticket(
    db: Database, cfg: SsoConfig, ticket: str, now: Optional[datetime] = None
) -> Tuple[int, Dict[str, Any]]:
    now = now or datetime.now(timezone.utc)
    try:
        claims = verify_ticket(ticket, cfg, now)
    except TicketError:
        return 401, {"error": "unauthorized", "message": "登录已失效，请重新登录", "login_url": cfg.login_url}

    tenant_id = f"acct_{claims['acct']}"
    workspace_id = f"ws_{claims['acct']}"
    user_id = f"sage_{claims['sub']}"
    role = ROLE_MAP[claims["role"]]
    token = secrets.token_urlsafe(32)
    expires = now + timedelta(hours=cfg.session_ttl_hours)
    try:
        with db.transaction():
            db.execute("INSERT INTO sso_ticket_uses(jti, used_at) VALUES (?, ?)", (claims["jti"], _iso(now)))
            db.execute(
                "INSERT OR IGNORE INTO tenants(tenant_id, workspace_id, name) VALUES (?, ?, ?)",
                (tenant_id, workspace_id, str(claims.get("acct_name") or "Sage 账号")[:120]),
            )
            row = db.fetch_one("SELECT workspace_id FROM tenants WHERE tenant_id = ?", (tenant_id,))
            workspace_id = str(row["workspace_id"])
            db.execute(
                "INSERT INTO users(user_id, tenant_id, workspace_id, email_hash, display_name, role) "
                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET role = excluded.role "
                "WHERE users.tenant_id = excluded.tenant_id",
                (user_id, tenant_id, workspace_id, _hash(claims["sub"]), "Sage 成员", role),
            )
            owner = db.fetch_one("SELECT tenant_id FROM users WHERE user_id = ? AND tenant_id = ?", (user_id, tenant_id))
            if owner is None:
                raise TicketError("user belongs to another account")
            db.execute(
                "INSERT INTO auth_sessions(session_id, tenant_id, workspace_id, user_id, role, token_sha256, expires_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (f"ses_{uuid.uuid4().hex}", tenant_id, workspace_id, user_id, role, _hash(token), _iso(expires)),
            )
    except sqlite3.IntegrityError:
        return 401, {"error": "unauthorized", "message": "登录链接已使用，请重新登录", "login_url": cfg.login_url}
    except TicketError:
        return 403, {"error": "forbidden", "message": "该账号无法进入此工作台", "login_url": cfg.login_url}
    return 200, {"token": token, "expires_at": _iso(expires), "role": role, "workspace_id": workspace_id}


class SessionTokenStore(Mapping[str, Dict[str, Any]]):
    """Token lookup for authenticate_request: DB-backed SSO sessions plus optional static dev tokens."""

    def __init__(self, db: Database, static_tokens: Optional[Mapping[str, Dict[str, Any]]] = None) -> None:
        self.db = db
        self.static = dict(static_tokens or {})

    def get(self, token: Any, default: Any = None) -> Any:  # type: ignore[override]
        if not isinstance(token, str) or not token:
            return default
        if token in self.static:
            return self.static[token]
        row = self.db.fetch_one(
            "SELECT tenant_id, workspace_id, user_id, role FROM auth_sessions "
            "WHERE token_sha256 = ? AND revoked_at IS NULL AND expires_at > ?",
            (_hash(token), _iso(datetime.now(timezone.utc))),
        )
        return dict(row) if row else default

    def __getitem__(self, token: str) -> Dict[str, Any]:
        found = self.get(token)
        if found is None:
            raise KeyError(token)
        return found

    def __iter__(self):
        return iter(self.static)

    def __len__(self) -> int:
        return len(self.static)

    def revoke(self, token: str) -> bool:
        session = self.get(token)
        if not session or token in self.static:
            return False
        self.db.execute(
            "UPDATE auth_sessions SET revoked_at = ? WHERE token_sha256 = ? AND tenant_id = ?",
            (_iso(datetime.now(timezone.utc)), _hash(token), session["tenant_id"]),
        )
        return True
