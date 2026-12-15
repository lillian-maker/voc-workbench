"""Enterprise 401 Auth + 4-Level expert_grants Hard RBAC Serializer (A16 + CR-13)."""

from __future__ import annotations

import copy
import json
import uuid
from typing import Any, Dict, FrozenSet, Mapping, Optional, Tuple

from .db import Database
from .pii import BLACKLISTED_FIELDS, redact_pii


RAW_QUOTE_KEYS: FrozenSet[str] = frozenset(
    {
        "evidences",
        "quotes",
        "content_redacted",
        "raw_text",
        "masked_text",
        "raw_answer_redacted",
        "translated_zh",
        "translated_en",
    }
)


class UnauthorizedError(PermissionError):
    """HTTP 401 authentication failure (A16)."""

    status_code: int = 401

    def __init__(self, message: str = "Authentication required") -> None:
        super().__init__(message)
        self.status_code = 401


class ForbiddenError(PermissionError):
    """HTTP 403 authorization / RBAC / revoked grant failure (CR-13)."""

    status_code: int = 403

    def __init__(self, message: str = "Forbidden") -> None:
        super().__init__(message)
        self.status_code = 403


def authenticate_request(
    headers: Mapping[str, str],
    token_store: Mapping[str, Dict[str, Any]],
) -> Tuple[str, str, str]:
    """Authenticate an enterprise request via Bearer token; raise UnauthorizedError(401) on failure."""
    auth_header: Optional[str] = None
    for key, value in headers.items():
        if key.lower() == "authorization":
            auth_header = value
            break

    if not auth_header or not isinstance(auth_header, str):
        raise UnauthorizedError("Missing Authorization header")

    parts = auth_header.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise UnauthorizedError("Malformed Authorization header; expected 'Bearer <token>'")

    token = parts[1].strip()
    session = token_store.get(token)
    if not session or session.get("revoked") or session.get("expired"):
        raise UnauthorizedError("Invalid or expired authentication token")

    tenant_id = session.get("tenant_id")
    user_id = session.get("user_id")
    role = session.get("role")
    if not tenant_id or not user_id or not role:
        raise UnauthorizedError("Incomplete authentication principal")

    return str(tenant_id), str(user_id), str(role)


def write_audit_log(
    db: Database,
    *,
    tenant_id: str,
    workspace_id: str,
    actor_id: str,
    actor_type: str,
    action: str,
    resource_type: str,
    status: str,
    resource_id: Optional[str] = None,
    grant_id: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
) -> str:
    """Append an immutable entry to audit_logs (CR-13)."""
    audit_id = f"aud_{uuid.uuid4().hex[:12]}"
    with db.transaction():
        db.execute(
            """
            INSERT INTO audit_logs (
                audit_id, tenant_id, workspace_id, actor_id, actor_type,
                action, resource_type, resource_id, grant_id, status, details_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                audit_id,
                tenant_id,
                workspace_id,
                actor_id,
                actor_type,
                action,
                resource_type,
                resource_id,
                grant_id,
                status,
                json.dumps(details or {}, ensure_ascii=False),
            ),
        )
    return audit_id


def verify_expert_grant(
    db: Database,
    *,
    tenant_id: str,
    workspace_id: str,
    expert_id: str,
    grant_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Load an expert_grants record and reject missing or revoked grants with 403 + audit log."""
    where = "expert_id = ?"
    params: Tuple[Any, ...] = (expert_id,)
    if grant_id is not None:
        where = "grant_id = ? AND expert_id = ?"
        params = (grant_id, expert_id)

    rows = db.tenant_select(
        "expert_grants",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        where=where,
        params=params,
        order_by="granted_at DESC",
        limit=1,
    )
    if not rows:
        write_audit_log(
            db,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            actor_id=expert_id,
            actor_type="expert",
            action="expert_grant_check",
            resource_type="expert_grants",
            resource_id=grant_id,
            status="denied",
            details={"reason": "grant_not_found"},
        )
        raise ForbiddenError("No valid expert grant found")

    grant = rows[0]
    if grant.get("revoked_at"):
        write_audit_log(
            db,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            actor_id=expert_id,
            actor_type="expert",
            action="expert_grant_revoked_access",
            resource_type="expert_grants",
            resource_id=grant["grant_id"],
            grant_id=grant["grant_id"],
            status="denied",
            details={"revoked_at": grant["revoked_at"]},
        )
        raise ForbiddenError("Expert grant has been revoked")

    return grant


def _strip_recursive(obj: Any, forbidden_keys: FrozenSet[str], re_redact_strings: bool) -> Any:
    if isinstance(obj, dict):
        result: Dict[str, Any] = {}
        for k, v in obj.items():
            if isinstance(k, str) and k.lower() in forbidden_keys:
                continue
            result[k] = _strip_recursive(v, forbidden_keys, re_redact_strings)
        return result
    if isinstance(obj, list):
        return [_strip_recursive(item, forbidden_keys, re_redact_strings) for item in obj]
    if re_redact_strings and isinstance(obj, str):
        redacted, _ = redact_pii(obj)
        return redacted
    return copy.deepcopy(obj)


def serialize_for_expert(
    payload: Any,
    grant_level: int,
    scope: Dict[str, Any],
    *,
    db: Optional[Database] = None,
) -> Any:
    """Enforce hard serialization stripping for 4-level expert_grants (CR-13).

    - Revoked grant (`scope['revoked_at']` set) -> raises ForbiddenError(403) immediately & writes audit_logs.
    - Level 4 (aggregated metrics only): HARD-STRIPS all raw quotes (`evidences`, `quotes`,
      `content_redacted`, `raw_text`, etc.) and any PII keys recursively.
    - Level 3 (de-identified quotes allowed for scoped product/theme): verifies `scope_ref_id`
      match and re-runs `redact_pii` across all string values.
    - Levels 1-2: strips blacklisted PII fields and enforces scope match if requested.
    """
    tenant_id = str(scope.get("tenant_id") or "unknown_tenant")
    workspace_id = str(scope.get("workspace_id") or "unknown_workspace")
    expert_id = str(scope.get("expert_id") or "unknown_expert")
    grant_id = scope.get("grant_id")

    if scope.get("revoked_at"):
        if db is not None:
            write_audit_log(
                db,
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                actor_id=expert_id,
                actor_type="expert",
                action="expert_serialize_revoked",
                resource_type="expert_grants",
                resource_id=grant_id,
                grant_id=grant_id,
                status="denied",
                details={"revoked_at": scope.get("revoked_at"), "grant_level": grant_level},
            )
        raise ForbiddenError("Expert grant has been revoked")

    if grant_level not in (1, 2, 3, 4):
        raise ForbiddenError(f"Unsupported expert grant level: {grant_level}")

    if grant_level == 4:
        forbidden = BLACKLISTED_FIELDS | RAW_QUOTE_KEYS
        serialized = _strip_recursive(payload, forbidden_keys=forbidden, re_redact_strings=False)
        if db is not None:
            write_audit_log(
                db,
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                actor_id=expert_id,
                actor_type="expert",
                action="expert_serialize_level4",
                resource_type="aggregated_metrics",
                grant_id=grant_id,
                status="allowed",
                details={"stripped_raw_quotes": True},
            )
        return serialized

    # Level 3 (and 1/2 when requested_scope_ref_id is supplied): verify scope_ref_id boundary
    granted_ref = scope.get("scope_ref_id")
    requested_ref = scope.get("requested_scope_ref_id")
    if requested_ref is None and isinstance(payload, dict):
        requested_ref = (
            payload.get("scope_ref_id")
            or payload.get("product_id")
            or payload.get("theme_id")
        )

    if grant_level == 3:
        if not granted_ref or not requested_ref or str(granted_ref) != str(requested_ref):
            if db is not None:
                write_audit_log(
                    db,
                    tenant_id=tenant_id,
                    workspace_id=workspace_id,
                    actor_id=expert_id,
                    actor_type="expert",
                    action="expert_serialize_scope_mismatch",
                    resource_type="scoped_quotes",
                    resource_id=str(requested_ref) if requested_ref is not None else None,
                    grant_id=grant_id,
                    status="denied",
                    details={"granted_scope_ref_id": granted_ref, "requested_scope_ref_id": requested_ref},
                )
            raise ForbiddenError(
                f"Scope mismatch: grant allows '{granted_ref}', requested '{requested_ref}'"
            )

        serialized = _strip_recursive(
            payload, forbidden_keys=BLACKLISTED_FIELDS, re_redact_strings=True
        )
        if db is not None:
            write_audit_log(
                db,
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                actor_id=expert_id,
                actor_type="expert",
                action="expert_serialize_level3",
                resource_type="scoped_quotes",
                resource_id=str(granted_ref),
                grant_id=grant_id,
                status="allowed",
                details={"re_redacted": True},
            )
        return serialized

    # Levels 1 and 2
    if granted_ref and requested_ref and str(granted_ref) != str(requested_ref):
        if db is not None:
            write_audit_log(
                db,
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                actor_id=expert_id,
                actor_type="expert",
                action="expert_serialize_scope_mismatch",
                resource_type="scoped_data",
                resource_id=str(requested_ref),
                grant_id=grant_id,
                status="denied",
                details={"granted_scope_ref_id": granted_ref, "requested_scope_ref_id": requested_ref},
            )
        raise ForbiddenError(
            f"Scope mismatch: grant allows '{granted_ref}', requested '{requested_ref}'"
        )

    serialized = _strip_recursive(
        payload, forbidden_keys=BLACKLISTED_FIELDS, re_redact_strings=True
    )
    if db is not None:
        write_audit_log(
            db,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            actor_id=expert_id,
            actor_type="expert",
            action=f"expert_serialize_level{grant_level}",
            resource_type="scoped_data",
            resource_id=str(granted_ref) if granted_ref else None,
            grant_id=grant_id,
            status="allowed",
            details={"re_redacted": True},
        )
    return serialized
