"""Fail-closed activation policy for evaluation and production profiles."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from ..contracts.common import StrictFrozenModel
from ..contracts.dictionary import DictionaryReleaseStatus
from ..contracts.job import ServiceProfile


class ActivationStatus(StrEnum):
    ACTIVE = "active"
    BLOCKED = "blocked"
    DISABLED = "disabled"


class ActivationEvidence(StrictFrozenModel):
    release_status: DictionaryReleaseStatus
    mapping_status: str = Field(min_length=1)
    invalid_tag_count: int = Field(default=0, ge=0)
    orphan_tag_count: int = Field(default=0, ge=0)
    independent_holdout: bool = False
    holdout_rows: int = Field(default=0, ge=0)
    weighted_precision: float | None = Field(default=None, ge=0, le=1)
    macro_precision: float | None = Field(default=None, ge=0, le=1)
    drift_remediation_approved: bool = False
    scope_lineage_resolved: bool = False
    security_approved: bool = False
    privacy_approved: bool = False
    tenant_isolation_verified: bool = False
    operations_recovery_verified: bool = False
    rollback_ready: bool = False
    quality_gate_passed: bool = False


class ActivationDecision(StrictFrozenModel):
    profile: ServiceProfile
    allowed: bool
    status: ActivationStatus
    blocking_reasons: tuple[str, ...] = ()


def can_activate_profile(
    profile: ServiceProfile | str,
    evidence: ActivationEvidence,
) -> ActivationDecision:
    """Return every unmet gate without enabling a disabled profile."""

    selected = ServiceProfile(profile)
    reasons: list[str] = []
    enabled = selected is ServiceProfile.EVALUATION
    if not enabled:
        reasons.append("profile_disabled")

    allowed_statuses = (
        {
            DictionaryReleaseStatus.EVALUATION,
            DictionaryReleaseStatus.APPROVED,
            DictionaryReleaseStatus.ACTIVE,
        }
        if selected is ServiceProfile.EVALUATION
        else {
            DictionaryReleaseStatus.APPROVED,
            DictionaryReleaseStatus.ACTIVE,
        }
    )
    if evidence.release_status not in allowed_statuses:
        reasons.append("release_status_not_approved")

    allowed_mappings = (
        {
            "approved_subset",
            "complete",
            "approved_full",
            "complete_with_deprecations",
        }
        if selected is ServiceProfile.EVALUATION
        else {"complete", "approved_full", "complete_with_deprecations"}
    )
    if evidence.mapping_status not in allowed_mappings:
        reasons.append("mapping_contract_incomplete")
    if evidence.invalid_tag_count:
        reasons.append("invalid_tags_present")
    if evidence.orphan_tag_count:
        reasons.append("orphan_tags_present")

    if selected is ServiceProfile.PRODUCTION:
        if not evidence.independent_holdout:
            reasons.append("independent_holdout_missing")
        if evidence.holdout_rows < 200:
            reasons.append("holdout_sample_too_small")
        if (
            evidence.weighted_precision is None
            or evidence.macro_precision is None
        ):
            reasons.append("holdout_precision_missing")
        elif (
            evidence.weighted_precision < 0.85
            or evidence.macro_precision < 0.85
        ):
            reasons.append("holdout_precision_below_threshold")
        _require_approval(
            reasons,
            evidence.drift_remediation_approved,
            "drift_remediation_approval_missing",
        )
        _require_approval(
            reasons,
            evidence.scope_lineage_resolved,
            "scope_lineage_unresolved",
        )
        _require_approval(
            reasons,
            evidence.security_approved,
            "security_approval_missing",
        )
        _require_approval(
            reasons,
            evidence.privacy_approved,
            "privacy_approval_missing",
        )
        _require_approval(
            reasons,
            evidence.tenant_isolation_verified,
            "tenant_isolation_verification_missing",
        )
        _require_approval(
            reasons,
            evidence.operations_recovery_verified,
            "operations_recovery_verification_missing",
        )
        _require_approval(
            reasons,
            evidence.rollback_ready,
            "rollback_readiness_missing",
        )
        _require_approval(
            reasons,
            evidence.quality_gate_passed,
            "quality_gate_not_passed",
        )

    if not reasons:
        status = ActivationStatus.ACTIVE
    elif not enabled:
        status = ActivationStatus.DISABLED
    else:
        status = ActivationStatus.BLOCKED
    return ActivationDecision(
        profile=selected,
        allowed=not reasons,
        status=status,
        blocking_reasons=tuple(reasons),
    )


def _require_approval(
    reasons: list[str],
    approved: bool,
    reason: str,
) -> None:
    if not approved:
        reasons.append(reason)
