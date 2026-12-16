"""Core event tracking (PRD 11.2): whitelisted names and properties, no PII, never breaks a request."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Mapping, Optional, Tuple

from .db import Database
from .pii import redact_pii

_STR, _INT, _NUM, _BOOL, _LIST = "str", "int", "num", "bool", "list"

# name -> (origin, {prop: type or allowed values})
EVENT_SCHEMA: Dict[str, Tuple[str, Dict[str, Any]]] = {
    "wb_onboard_submit": ("client", {"platform": _STR, "goal_type": _STR, "competitor_count": _INT}),
    "wb_onboard_first_paint": ("client", {"elapsed_sec": _NUM, "voice_count": _INT, "has_p0_safety": _BOOL}),
    "wb_home_view": ("client", {"lens_selected": _STR, "p0_count": _INT, "focus_count": _INT}),
    "wb_lens_switch": ("client", {"from_lens": _STR, "to_lens": _STR}),
    "wb_evidence_drawer_open": (
        "client",
        {"source_page": _STR, "metric_name": _STR, "evidence_count": _INT, "is_translated": _BOOL},
    ),
    "wb_label_feedback": (
        "client",
        {"theme_id": _STR, "feedback_type": {"confirm_cause", "wrong_label", "wrong_cause"}, "claim_id": _STR},
    ),
    "wb_query_execute": (
        "server",
        {
            "query_type": {"data", "redirect_app"},
            "latency_ms": _INT,
            "daily_quota_used": _INT,
            "hit_quota_limit": _BOOL,
        },
    ),
    "wb_handoff_to_app": (
        "server",
        {"discovery_type": _STR, "item_count": _INT, "target_experts": _LIST, "has_confirmed_cause": _BOOL},
    ),
    "wb_report_plan_confirm": (
        "server",
        {"template_code": _INT, "tier": {"std", "deep", "full"}, "est_credits": _NUM, "is_first_free": _BOOL},
    ),
    "wb_report_delivered": (
        "server",
        {"report_id": _STR, "template_code": _INT, "qa_passed": _BOOL, "actual_cost_usd": _NUM, "cache_hit_ratio": _NUM},
    ),
    "wb_report_appeal": ("server", {"report_id": _STR, "checklist_failed_items": _LIST, "appeal_result": _STR}),
    "wb_connector_oauth": (
        "server",
        {
            "platform": _STR,
            "action": {"connect", "disconnect", "csv_fallback"},
            "n2_est_upgrade": _NUM,
            "n2_actual_upgrade": _NUM,
        },
    ),
    "wb_expert_api_call": (
        "server",
        {"expert_id": _STR, "capability": _STR, "grant_level": _INT, "status_code": _INT, "daily_quota_used": _INT},
    ),
    "wb_retest_result": (
        "server",
        {"action_id": _STR, "eval_method": {"did", "its", "prepost"}, "verdict": _STR, "is_relapsed": _BOOL},
    ),
}

CLIENT_EVENTS = frozenset(n for n, (origin, _) in EVENT_SCHEMA.items() if origin == "client")
TIER_KEYS = {"标准": "std", "深度": "deep", "全量": "full"}
# PRD 5.3: viewers may read everything but must not confirm or correct labels.
_FEEDBACK_ROLES = frozenset({"admin", "owner", "operator"})
CORRECTION_TYPES = ("wrong_label", "wrong_cause")
_MAX_STR = 64


class EventRejected(ValueError):
    pass


def _clean_str(value: Any) -> Optional[str]:
    text = str(value)[:_MAX_STR]
    _, findings = redact_pii(text)
    # Drop rather than store a redacted copy: event props must never carry free text.
    return None if findings else text


def sanitize_props(event_name: str, props: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    if event_name not in EVENT_SCHEMA:
        raise EventRejected(f"unknown event '{event_name}'")
    spec = EVENT_SCHEMA[event_name][1]
    clean: Dict[str, Any] = {}
    for key, kind in spec.items():
        if not props or key not in props or props[key] is None:
            continue
        value = props[key]
        try:
            if isinstance(kind, set):
                if str(value) in kind:
                    clean[key] = str(value)
            elif kind == _BOOL:
                clean[key] = bool(value)
            elif kind == _INT:
                clean[key] = int(value)
            elif kind == _NUM:
                clean[key] = round(float(value), 4)
            elif kind == _LIST:
                items = [_clean_str(v) for v in list(value)[:20]]
                clean[key] = [v for v in items if v is not None]
            else:
                text = _clean_str(value)
                if text is not None:
                    clean[key] = text
        except (TypeError, ValueError):
            continue
    return clean


def record_event(
    db: Database,
    *,
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    user_role: str,
    event_name: str,
    props: Optional[Mapping[str, Any]] = None,
    origin: str = "server",
) -> Optional[str]:
    """Store one event. Tracking failures are swallowed so they never fail the user's action."""
    clean = sanitize_props(event_name, props)
    event_id = f"evt_{uuid.uuid4().hex[:16]}"
    try:
        db.execute(
            "INSERT INTO product_events(event_id, tenant_id, workspace_id, user_id, user_role, event_name, origin, props_json) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (event_id, tenant_id, workspace_id, user_id, user_role, event_name, origin, json.dumps(clean, ensure_ascii=False)),
        )
    except sqlite3.Error:
        return None
    return event_id


def record_client_event(
    db: Database,
    *,
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    user_role: str,
    params: Mapping[str, Any],
) -> Tuple[int, Dict[str, Any]]:
    name = str(params.get("event_name") or "")
    if name not in CLIENT_EVENTS:
        return 400, {"error": "bad_request", "message": "event_name is not a client event"}
    if name == "wb_label_feedback" and user_role not in _FEEDBACK_ROLES:
        return 403, {"error": "forbidden", "message": "Viewers cannot confirm or correct labels"}
    props = params.get("props") if isinstance(params.get("props"), Mapping) else {}
    if name == "wb_label_feedback":
        clean = sanitize_props(name, props)
        if "feedback_type" not in clean or "claim_id" not in clean:
            return 400, {"error": "bad_request", "message": "feedback_type and claim_id are required"}
    event_id = record_event(
        db,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        user_id=user_id,
        user_role=user_role,
        event_name=name,
        props=props,
        origin="client",
    )
    return 202, {"accepted": event_id is not None}


_REVIEW_STATUSES = ("launched_waiting", "improved", "ineffective", "uncertain", "relapsed", "closed")


def internal_metrics(db: Database, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Sage-internal operating metrics (PRD 11.1); never shown to sellers."""
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
    marks = ",".join("?" for _ in _REVIEW_STATUSES)
    loops = db.fetch_all(
        f"SELECT tenant_id, COUNT(*) AS n FROM action_items WHERE created_at >= ? AND app_task_id IS NOT NULL "
        f"AND status IN ({marks}) GROUP BY tenant_id",
        (since, *_REVIEW_STATUSES),
    )
    counts = db.fetch_all(
        "SELECT tenant_id, event_name, COUNT(*) AS n FROM product_events WHERE occurred_at >= ? "
        "GROUP BY tenant_id, event_name",
        (since,),
    )
    by_event: Dict[str, int] = {}
    for row in counts:
        by_event[row["event_name"]] = by_event.get(row["event_name"], 0) + int(row["n"])
    query_users = db.fetch_all(
        "SELECT tenant_id, user_id, MAX(CASE WHEN json_extract(props_json, '$.hit_quota_limit') = 1 THEN 1 ELSE 0 END) AS hit "
        "FROM product_events WHERE event_name = 'wb_query_execute' AND occurred_at >= ? "
        "GROUP BY tenant_id, user_id",
        (since,),
    )
    corrections = db.fetch_one(
        "SELECT COUNT(DISTINCT tenant_id || ':' || json_extract(props_json, '$.claim_id')) AS n FROM product_events "
        "WHERE event_name = 'wb_label_feedback' AND occurred_at >= ? "
        "AND json_extract(props_json, '$.feedback_type') IN (?, ?)",
        (since, *CORRECTION_TYPES),
    )
    drawer_opens = by_event.get("wb_evidence_drawer_open", 0)
    handoffs = by_event.get("wb_handoff_to_app", 0)
    return {
        "window_days": 7,
        "north_star_weekly_closed_loops": sum(int(r["n"]) for r in loops),
        "closed_loops_by_tenant": {r["tenant_id"]: int(r["n"]) for r in loops},
        "handoff_rate": round(handoffs / drawer_opens, 4) if drawer_opens else None,
        "quota_hit_account_share": (
            round(sum(int(r["hit"]) for r in query_users) / len(query_users), 4) if query_users else None
        ),
        "corrected_claims": int(corrections["n"]) if corrections else 0,
        "event_counts": by_event,
    }
