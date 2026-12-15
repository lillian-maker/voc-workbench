"""4 Publish Gates Engine (CR-14): Claim Registry, Atomic Publish, Consistency, Missing-Build Alerts."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence

from .db import Database


class PublishGateError(RuntimeError):
    """Raised when any CR-14 publish gate fails."""


REQUIRED_TUPLE_FIELDS = (
    "value",
    "numerator",
    "denominator",
    "ci_low",
    "ci_high",
    "caliber",
    "param_version",
)


def _parse_iso_utc(ts: str) -> datetime:
    """Parse ISO-8601 UTC timestamp strings in Python 3.9."""
    cleaned = ts.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    if " " in cleaned and "T" not in cleaned:
        cleaned = cleaned.replace(" ", "T", 1)
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def register_claims(
    db: Database,
    tenant_id: str,
    workspace_id: str,
    claims: Sequence[Dict[str, Any]],
) -> List[str]:
    """Gate 1: Validate and register numeric claims (5-tuple + param_version) into claim_registry."""
    if not claims:
        raise PublishGateError("Gate 1 failed: at least one claim is required for registration")

    registered_ids: List[str] = []
    with db.transaction():
        for idx, claim in enumerate(claims):
            for field in ("metric_name", "object_id", "time_window") + REQUIRED_TUPLE_FIELDS:
                if field not in claim or claim[field] is None or claim[field] == "":
                    raise PublishGateError(
                        f"Gate 1 failed: claim[{idx}] missing required field '{field}'"
                    )

            value = float(claim["value"])
            numerator = float(claim["numerator"])
            denominator = float(claim["denominator"])
            ci_low = float(claim["ci_low"])
            ci_high = float(claim["ci_high"])

            if denominator < 0:
                raise PublishGateError(
                    f"Gate 1 failed: claim[{idx}] denominator cannot be negative ({denominator})"
                )
            if not (ci_low - 1e-9 <= value <= ci_high + 1e-9):
                raise PublishGateError(
                    f"Gate 1 failed: claim[{idx}] value {value} outside CI [{ci_low}, {ci_high}]"
                )

            claim_id = str(claim.get("claim_id") or f"clm_{uuid.uuid4().hex[:12]}")
            snapshot_id = claim.get("snapshot_id")

            db.execute(
                """
                INSERT INTO claim_registry (
                    claim_id, tenant_id, workspace_id, snapshot_id,
                    metric_name, object_id, time_window,
                    value, numerator, denominator, ci_low, ci_high,
                    caliber, param_version
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (claim_id) DO UPDATE SET
                    snapshot_id = excluded.snapshot_id,
                    value = excluded.value,
                    numerator = excluded.numerator,
                    denominator = excluded.denominator,
                    ci_low = excluded.ci_low,
                    ci_high = excluded.ci_high,
                    caliber = excluded.caliber,
                    param_version = excluded.param_version
                """,
                (
                    claim_id,
                    tenant_id,
                    workspace_id,
                    snapshot_id,
                    str(claim["metric_name"]),
                    str(claim["object_id"]),
                    str(claim["time_window"]),
                    value,
                    numerator,
                    denominator,
                    ci_low,
                    ci_high,
                    str(claim["caliber"]),
                    str(claim["param_version"]),
                ),
            )
            registered_ids.append(claim_id)

    return registered_ids


def assert_cross_page_consistency(
    db: Database,
    tenant_id: str,
    workspace_id: str,
    claim_ids: Sequence[str],
    report_values: Optional[Dict[str, float]] = None,
    tolerance: float = 0.0001,
) -> bool:
    """Gate 3: Verify report numbers match claim_registry and metric_snapshots within tolerance."""
    if not claim_ids:
        raise PublishGateError("Gate 3 failed: claim_ids cannot be empty")

    for claim_id in claim_ids:
        rows = db.tenant_select(
            "claim_registry",
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            where="claim_id = ?",
            params=(claim_id,),
        )
        if not rows:
            raise PublishGateError(
                f"Gate 3 failed: claim '{claim_id}' not found in claim_registry for tenant '{tenant_id}'"
            )
        claim = rows[0]

        # Check report-rendered numbers against claim_registry
        if report_values is not None and claim_id in report_values:
            reported_val = float(report_values[claim_id])
            delta = abs(reported_val - float(claim["value"]))
            if delta > tolerance:
                raise PublishGateError(
                    f"Gate 3 failed: report value mismatch for claim '{claim_id}' "
                    f"(report={reported_val}, registry={claim['value']}, delta={delta:.6f} > {tolerance})"
                )

        # Check claim_registry against metric_snapshots
        snapshot: Optional[Dict[str, Any]] = None
        if claim.get("snapshot_id"):
            snap_rows = db.tenant_select(
                "metric_snapshots",
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                where="snapshot_id = ?",
                params=(claim["snapshot_id"],),
            )
            if not snap_rows:
                raise PublishGateError(
                    f"Gate 3 failed: linked snapshot '{claim['snapshot_id']}' not found for claim '{claim_id}'"
                )
            snapshot = snap_rows[0]
        else:
            snap_rows = db.tenant_select(
                "metric_snapshots",
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                where="metric_name = ? AND object_id = ? AND time_window = ? AND param_version = ?",
                params=(
                    claim["metric_name"],
                    claim["object_id"],
                    claim["time_window"],
                    claim["param_version"],
                ),
                order_by="computed_at DESC",
                limit=1,
            )
            if snap_rows:
                snapshot = snap_rows[0]

        if snapshot is not None:
            for field in ("value", "numerator", "denominator", "ci_low", "ci_high"):
                delta = abs(float(claim[field]) - float(snapshot[field]))
                if delta > tolerance:
                    raise PublishGateError(
                        f"Gate 3 failed: cross-page mismatch on '{field}' for claim '{claim_id}' "
                        f"(claim={claim[field]}, snapshot={snapshot[field]}, delta={delta:.6f} > {tolerance})"
                    )

    return True


def atomic_publish_report(
    db: Database,
    tenant_id: str,
    workspace_id: str,
    report_id: str,
    *,
    report_values: Optional[Dict[str, float]] = None,
    tolerance: float = 0.0001,
    artifact_sync_hook: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Gate 2: Transactionally publish a report + create App artifact_pointer_id, rolling back on failure."""
    with db.transaction():
        rows = db.tenant_select(
            "reports",
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            where="report_id = ?",
            params=(report_id,),
        )
        if not rows:
            raise PublishGateError(
                f"Gate 2 failed: report '{report_id}' not found for tenant '{tenant_id}'"
            )
        report = rows[0]

        # CR-03: Template 3 (Monthly NPS) must carry an explicit estimate disclaimer.
        if int(report["template_code"]) == 3 and not (report.get("nps_estimate_disclaimer") or "").strip():
            raise PublishGateError(
                "Gate 2 failed: NPS report (template_code=3) requires nps_estimate_disclaimer (CR-03)"
            )

        claim_ids = json.loads(report["claim_ids_json"] or "[]")
        if not claim_ids:
            raise PublishGateError(
                f"Gate 2 failed: report '{report_id}' references zero registered claims"
            )

        # Gate 3 consistency check inside the publishing transaction
        assert_cross_page_consistency(
            db,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            claim_ids=claim_ids,
            report_values=report_values,
            tolerance=tolerance,
        )

        pointer_id = f"art_{uuid.uuid4().hex[:12]}"

        db.execute(
            """
            INSERT INTO app_artifact_pointers (
                pointer_id, tenant_id, workspace_id, report_id,
                template_code, version, param_version
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                pointer_id,
                tenant_id,
                workspace_id,
                report_id,
                int(report["template_code"]),
                int(report["version"]),
                str(report["param_version"]),
            ),
        )

        db.execute(
            """
            UPDATE reports
            SET publish_status = 'published',
                app_artifact_pointer_id = ?,
                published_at = CURRENT_TIMESTAMP
            WHERE report_id = ? AND tenant_id = ? AND workspace_id = ?
            """,
            (pointer_id, report_id, tenant_id, workspace_id),
        )

        pointer_payload = {
            "report_id": report_id,
            "tenant_id": tenant_id,
            "workspace_id": workspace_id,
            "app_artifact_pointer_id": pointer_id,
            "template_code": int(report["template_code"]),
            "version": int(report["version"]),
            "param_version": str(report["param_version"]),
            "publish_status": "published",
        }

        if artifact_sync_hook is not None:
            # Any exception here triggers full transaction rollback of both tables.
            artifact_sync_hook(pointer_payload)

    return pointer_payload


def check_missing_build_alert(
    db: Database,
    tenant_id: str,
    workspace_id: str,
    *,
    now: Optional[datetime] = None,
    threshold_minutes: int = 30,
) -> List[Dict[str, Any]]:
    """Gate 4: Detect >30 min overdue scheduled builds and emit red-card alert payloads."""
    reference_now = now.astimezone(timezone.utc) if now is not None else datetime.now(timezone.utc)
    pending_builds = db.tenant_select(
        "scheduled_builds",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        where="completed_at IS NULL AND status IN ('scheduled', 'running', 'overdue')",
    )

    alerts: List[Dict[str, Any]] = []
    for build in pending_builds:
        scheduled_dt = _parse_iso_utc(str(build["scheduled_at"]))
        overdue_minutes = (reference_now - scheduled_dt).total_seconds() / 60.0
        if overdue_minutes > threshold_minutes:
            alerts.append(
                {
                    "alert_level": "RED_CARD",
                    "alert_type": "MISSING_BUILD_OVERDUE",
                    "build_id": build["build_id"],
                    "job_name": build["job_name"],
                    "tenant_id": tenant_id,
                    "workspace_id": workspace_id,
                    "scheduled_at": build["scheduled_at"],
                    "overdue_minutes": round(overdue_minutes, 2),
                    "threshold_minutes": threshold_minutes,
                    "message": (
                        f"Missing build red-card alert: job '{build['job_name']}' "
                        f"is overdue by {round(overdue_minutes, 1)} minutes (> {threshold_minutes}m SLA)"
                    ),
                }
            )
    return alerts
