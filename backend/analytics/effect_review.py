"""N9 Effect Review & CR-10 3-in-1 action_items state machine."""

from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, FrozenSet, Mapping, Optional, Tuple, Union

from ..core.db import Database


STATUS_CN_MAP: Dict[str, str] = {
    "pending_handoff": "已派发 · 待专家接单",
    "app_in_progress": "App 处理中",
    "launched_waiting": "上线等回看",
    "improved": "口碑已改善",
    "ineffective": "无效",
    "uncertain": "不确定",
    "closed": "关闭",
    "relapsed": "复发重开",
}

CN_TO_STATUS_MAP: Dict[str, str] = {
    **{v: k for k, v in STATUS_CN_MAP.items()},
    "待交给 App": "pending_handoff",
}

ALLOWED_TRANSITIONS: Dict[str, FrozenSet[str]] = {
    "pending_handoff": frozenset({"app_in_progress", "closed"}),
    "app_in_progress": frozenset({"launched_waiting", "closed"}),
    "launched_waiting": frozenset({"improved", "ineffective", "uncertain", "closed"}),
    "improved": frozenset({"closed", "relapsed"}),
    "ineffective": frozenset({"app_in_progress", "closed", "relapsed"}),
    "uncertain": frozenset({"improved", "ineffective", "closed", "relapsed"}),
    "relapsed": frozenset({"app_in_progress", "launched_waiting", "closed"}),
    "closed": frozenset({"relapsed"}),
}


class InvalidStateTransitionError(ValueError):
    """Raised when an action_items status transition violates the CR-10 state machine."""


def normalize_status(status: str) -> str:
    s = status.strip()
    if s in STATUS_CN_MAP:
        return s
    if s in CN_TO_STATUS_MAP:
        return CN_TO_STATUS_MAP[s]
    raise InvalidStateTransitionError(f"Unknown action_items status: {status}")


def _parse_dt(ts: Optional[Union[str, datetime]]) -> datetime:
    if isinstance(ts, datetime):
        return ts.astimezone(timezone.utc) if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
    if isinstance(ts, str) and ts.strip():
        cleaned = ts.strip()
        if cleaned.endswith("Z"):
            cleaned = cleaned[:-1] + "+00:00"
        if " " in cleaned and "T" not in cleaned:
            cleaned = cleaned.replace(" ", "T", 1)
        dt = datetime.fromisoformat(cleaned)
        return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc)


def build_n9_retest_schedule(severity: str, launched_at: datetime) -> Dict[str, Any]:
    """Compute PRD v1.2 unified retest schedule (+7 / +21 / +30 days from voc_config)."""
    from ..core.voc_config import RETEST_SCHEDULE_CONFIG

    sev = str(severity or "P2").upper()
    offsets = tuple(RETEST_SCHEDULE_CONFIG["offsets_days"])
    return {
        "severity": sev,
        "offsets_days": list(offsets),
        "label": str(RETEST_SCHEDULE_CONFIG["label"]),
        "label_cn": str(RETEST_SCHEDULE_CONFIG["label_cn"]),
        "retest_dates": [
            (launched_at + timedelta(days=d)).isoformat() for d in offsets
        ],
    }


def transition_action_status(
    db: Database,
    tenant_id: str,
    workspace_id: str,
    action_id: str,
    target_status: str,
) -> Dict[str, Any]:
    """Validate and apply a CR-10 action_items state transition."""
    next_status = normalize_status(target_status)
    rows = db.tenant_select(
        "action_items",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        where="action_id = ?",
        params=(action_id,),
    )
    if not rows:
        raise KeyError(f"action_item '{action_id}' not found")
    current = rows[0]
    curr_status = str(current["status"])
    if next_status != curr_status and next_status not in ALLOWED_TRANSITIONS.get(curr_status, frozenset()):
        raise InvalidStateTransitionError(
            f"Transition '{curr_status}' -> '{next_status}' is not allowed"
        )

    with db.transaction():
        db.execute(
            """
            UPDATE action_items
            SET status = ?, updated_at = CURRENT_TIMESTAMP
            WHERE action_id = ? AND tenant_id = ? AND workspace_id = ?
            """,
            (next_status, action_id, tenant_id, workspace_id),
        )
    updated = dict(current)
    updated["status"] = next_status
    updated["status_cn"] = STATUS_CN_MAP[next_status]
    return updated


def sync_app_task_status(
    db: Database,
    action_id: str,
    app_status: str,
    launched_at: Optional[Union[str, datetime]] = None,
    *,
    tenant_id: str,
    workspace_id: str,
) -> Dict[str, Any]:
    """Read-only status sync from Sage App; auto-schedules N9 retests on launch."""
    rows = db.tenant_select(
        "action_items",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        where="action_id = ?",
        params=(action_id,),
    )
    row = rows[0] if rows else None

    if row is None:
        raise KeyError(f"action_item '{action_id}' not found")

    app_norm = app_status.strip().lower()
    if app_norm in ("queued", "in_progress", "assigned", "app_in_progress", "processing"):
        mapped_status = "app_in_progress"
    elif app_norm in ("launched", "deployed", "released", "done", "launched_waiting"):
        mapped_status = "launched_waiting"
    elif app_norm in ("closed", "cancelled"):
        mapped_status = "closed"
    else:
        mapped_status = normalize_status(app_status)

    curr_status = str(row["status"])
    # Allow multi-step sync from pending_handoff directly to launched_waiting
    if (
        mapped_status != curr_status
        and mapped_status not in ALLOWED_TRANSITIONS.get(curr_status, frozenset())
        and not (curr_status == "pending_handoff" and mapped_status == "launched_waiting")
    ):
        raise InvalidStateTransitionError(
            f"Cannot sync action '{action_id}' from '{curr_status}' to '{mapped_status}'"
        )

    launch_iso = row.get("launched_at")
    retest_schedule_json = row.get("retest_schedule")
    schedule_obj: Optional[Dict[str, Any]] = None

    if mapped_status == "launched_waiting":
        launch_dt = _parse_dt(launched_at)
        launch_iso = launch_dt.isoformat()
        schedule_obj = build_n9_retest_schedule(str(row["severity"]), launch_dt)
        retest_schedule_json = json.dumps(schedule_obj, ensure_ascii=False)

    with db.transaction():
        db.execute(
            """
            UPDATE action_items
            SET status = ?,
                launched_at = ?,
                retest_schedule = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE action_id = ? AND tenant_id = ? AND workspace_id = ?
            """,
            (mapped_status, launch_iso, retest_schedule_json, action_id, tenant_id, workspace_id),
        )

    result = dict(row)
    result["status"] = mapped_status
    result["status_cn"] = STATUS_CN_MAP[mapped_status]
    result["launched_at"] = launch_iso
    result["retest_schedule"] = retest_schedule_json
    if schedule_obj is not None:
        result["retest_schedule_parsed"] = schedule_obj
    return result


def _extract_rate_and_n(obs: Any) -> Tuple[float, Optional[float]]:
    if isinstance(obs, Mapping):
        if "rate" in obs:
            n = float(obs["n"]) if "n" in obs else (float(obs["denominator"]) if "denominator" in obs else None)
            return float(obs["rate"]), n
        num = float(obs.get("numerator", 0.0))
        den = float(obs.get("denominator", 0.0))
        return (num / den if den > 0 else 0.0), den
    if isinstance(obs, (tuple, list)) and len(obs) >= 2:
        num, den = float(obs[0]), float(obs[1])
        return (num / den if den > 0 else 0.0), den
    return float(obs), None


def evaluate_effect_backtest(
    pre_treat: Any,
    post_treat: Any,
    pre_ctrl: Any = None,
    post_ctrl: Any = None,
    *,
    concurrent_actions: int = 0,
    higher_is_better: bool = False,
    min_improvement: float = 0.02,
) -> Dict[str, Any]:
    """Evaluate post-launch effect using DiD (with control) or ITS (before-after)."""
    r_pre_t, n_pre_t = _extract_rate_and_n(pre_treat)
    r_post_t, n_post_t = _extract_rate_and_n(post_treat)
    treat_delta = r_post_t - r_pre_t

    has_control = pre_ctrl is not None and post_ctrl is not None
    if has_control:
        r_pre_c, n_pre_c = _extract_rate_and_n(pre_ctrl)
        r_post_c, n_post_c = _extract_rate_and_n(post_ctrl)
        ctrl_delta: Optional[float] = r_post_c - r_pre_c
        effect_delta = treat_delta - ctrl_delta
        eval_method = "DiD"
    else:
        r_pre_c, n_pre_c, r_post_c, n_post_c = 0.0, None, 0.0, None
        ctrl_delta = None
        effect_delta = treat_delta
        eval_method = "ITS"

    # Optional z-test p-value when sample sizes are available
    p_value: Optional[float] = None
    if n_pre_t and n_post_t and n_pre_t > 0 and n_post_t > 0:
        var_t = (r_pre_t * (1.0 - r_pre_t) / n_pre_t) + (r_post_t * (1.0 - r_post_t) / n_post_t)
        var_c = 0.0
        if has_control and n_pre_c and n_post_c and n_pre_c > 0 and n_post_c > 0:
            var_c = (r_pre_c * (1.0 - r_pre_c) / n_pre_c) + (r_post_c * (1.0 - r_post_c) / n_post_c)
        se = math.sqrt(max(1e-12, var_t + var_c))
        z = effect_delta / se
        p_value = round(math.erfc(abs(z) / math.sqrt(2.0)), 6)

    improvement = effect_delta if higher_is_better else -effect_delta
    multi_action_overlap = bool(concurrent_actions > 1)

    if improvement >= min_improvement and (p_value is None or p_value < 0.05):
        verdict = "uncertain" if (multi_action_overlap and improvement < min_improvement * 2.0) else "improved"
    elif improvement <= 0.0:
        verdict = "ineffective"
    else:
        verdict = "uncertain"

    return {
        "eval_method": eval_method,
        "pre_treat_rate": round(r_pre_t, 6),
        "post_treat_rate": round(r_post_t, 6),
        "treat_delta": round(treat_delta, 6),
        "ctrl_delta": round(ctrl_delta, 6) if ctrl_delta is not None else None,
        "effect_delta": round(effect_delta, 6),
        "improvement": round(improvement, 6),
        "p_value": p_value,
        "multi_action_overlap": multi_action_overlap,
        "verdict": verdict,
        "verdict_cn": STATUS_CN_MAP[verdict],
    }


def run_n9_retest(
    action_item: Mapping[str, Any],
    current_rate: float,
    baseline_rate: float,
    *,
    relapse_threshold_ratio: float = 0.80,
    db: Optional[Database] = None,
) -> Dict[str, Any]:
    """Run N9 scheduled retest; detect relapse and auto-reopen (`复发重开`)."""
    item = dict(action_item)
    curr_f = float(current_rate)
    base_f = float(baseline_rate)

    is_relapsed = bool(base_f > 0 and curr_f >= base_f * relapse_threshold_ratio)
    reopen_count = int(item.get("reopen_count", 0))

    if is_relapsed:
        reopen_count += 1
        new_status = "relapsed"
    else:
        new_status = str(item.get("status") or "improved")
        if new_status == "launched_waiting":
            new_status = "improved"

    item["is_relapsed"] = is_relapsed
    item["reopen_count"] = reopen_count
    item["status"] = new_status
    item["status_cn"] = STATUS_CN_MAP.get(new_status, new_status)
    item["retest_current_rate"] = round(curr_f, 6)
    item["retest_baseline_rate"] = round(base_f, 6)

    if db is not None and item.get("action_id"):
        if not item.get("tenant_id") or not item.get("workspace_id"):
            raise ValueError("action_item must carry tenant_id and workspace_id to be persisted")
        with db.transaction():
            db.execute(
                """
                UPDATE action_items
                SET is_relapsed = ?,
                    reopen_count = ?,
                    status = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE action_id = ? AND tenant_id = ? AND workspace_id = ?
                """,
                (
                    1 if is_relapsed else 0, reopen_count, new_status,
                    item["action_id"], item["tenant_id"], item["workspace_id"],
                ),
            )

    return item
