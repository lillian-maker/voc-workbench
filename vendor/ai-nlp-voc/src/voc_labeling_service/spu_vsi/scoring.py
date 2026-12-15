"""Deterministic record-level SPU-VSI scoring.

This module deliberately operates on already detected tag assignments. It does
not load VOC text, dictionaries, databases, or model providers. That keeps the
calculation boundary auditable and makes scoring reproducible from a frozen
input payload.
"""

from __future__ import annotations

import math
from collections import defaultdict
from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator

from ..contracts.common import StrictFrozenModel
from ..contracts.spu_vsi import (
    CriticalGate,
    ImpactLevel,
    PolarityPolicy,
    SpuAttributionPolicy,
    SpuVsiScoringPolicy,
    SpuVsiTagPolicy,
    VsiEligibility,
)


class DetectedPolarity(StrEnum):
    """Record-specific polarity used by contextual dictionary tags."""

    POSITIVE = "positive"
    NEGATIVE = "negative"
    NEUTRAL = "neutral"


class AssignmentExclusionReason(StrEnum):
    """Why a detected tag did not enter the record score."""

    BELOW_CONFIDENCE = "below_confidence"
    POLICY_EXCLUDED = "policy_excluded"
    ATTRIBUTION_NOT_CONFIRMED = "attribution_not_confirmed"
    CONTEXTUAL_POLARITY_MISSING = "contextual_polarity_missing"


class SpuVsiScoreStatus(StrEnum):
    """Whether the record produced an eligible SPU-VSI signal."""

    SCORED = "scored"
    NO_ELIGIBLE_ASSIGNMENTS = "no_eligible_assignments"


class ScoreQualityStatus(StrEnum):
    """Prevents a zero caused by missing signal from being read as neutral."""

    ELIGIBLE_SIGNAL = "eligible_signal"
    INSUFFICIENT_ELIGIBLE_SIGNAL = "insufficient_eligible_signal"


class SpuVsiTagAssignment(StrictFrozenModel):
    """A tag assignment plus the frozen dictionary policy used to score it."""

    assignment_id: str = Field(min_length=1)
    tag_id: str = Field(min_length=1)
    assignment_confidence: float = Field(ge=0.0, le=1.0)
    policy: SpuVsiTagPolicy
    detected_polarity: DetectedPolarity | None = None
    observed_impact: ImpactLevel | None = None
    attribution_confirmed: bool = False

    @model_validator(mode="after")
    def _validate_runtime_fields(self) -> "SpuVsiTagAssignment":
        if (
            self.detected_polarity is not None
            and self.policy.polarity_policy is not PolarityPolicy.CONTEXTUAL
        ):
            raise ValueError(
                "detected_polarity is only valid for contextual polarity policies"
            )
        if (
            self.observed_impact is not None
            and self.policy.vsi_eligibility is VsiEligibility.EXCLUDE
        ):
            raise ValueError("excluded policies cannot receive observed_impact")
        return self


class SpuVsiRecordInput(StrictFrozenModel):
    """Complete reproducible scoring input for one SPU-attributed VOC record."""

    schema_version: Literal["spu_vsi_record_input_v1"] = "spu_vsi_record_input_v1"
    record_id: str = Field(min_length=1)
    assignments: tuple[SpuVsiTagAssignment, ...] = ()

    @model_validator(mode="after")
    def _validate_unique_assignment_ids(self) -> "SpuVsiRecordInput":
        ids = [assignment.assignment_id for assignment in self.assignments]
        if len(ids) != len(set(ids)):
            raise ValueError("assignment_id must be unique within one record")
        return self


class SpuVsiAssignmentAudit(StrictFrozenModel):
    """Per-assignment calculation trace."""

    assignment_id: str
    tag_id: str
    issue_family_id: str | None
    assignment_confidence: float
    included: bool
    exclusion_reason: AssignmentExclusionReason | None = None
    resolved_impact: ImpactLevel | None = None
    impact_source: Literal["policy_default", "observed_impact", "impact_floor"] | None = (
        None
    )
    signed_score: int = 0
    selected_for_family: bool = False
    critical_gate: CriticalGate = CriticalGate.NONE


class SpuVsiFamilyContribution(StrictFrozenModel):
    """The single contribution retained after issue-family max-abs deduplication."""

    issue_family_id: str
    selected_assignment_id: str
    signed_score: int
    discarded_assignment_ids: tuple[str, ...] = ()


class SpuVsiRecordScore(StrictFrozenModel):
    """Auditable score result for one record."""

    schema_version: Literal["spu_vsi_record_score_v1"] = "spu_vsi_record_score_v1"
    record_id: str
    score_status: SpuVsiScoreStatus
    score_quality_status: ScoreQualityStatus
    raw_family_sum: int
    normalized_score_before_critical_cap: float
    final_score: float
    critical_gate_triggered: bool
    critical_cap_applied: bool
    critical_gates: tuple[CriticalGate, ...] = ()
    included_assignment_count: int = Field(ge=0)
    excluded_assignment_count: int = Field(ge=0)
    contributing_family_count: int = Field(ge=0)
    family_tie_break_rule: Literal[
        "max_abs_then_negative_then_confidence_then_assignment_id"
    ] = "max_abs_then_negative_then_confidence_then_assignment_id"
    normalization_formula: Literal["100*tanh(raw_family_sum/5)"] = (
        "100*tanh(raw_family_sum/5)"
    )
    assignment_audit: tuple[SpuVsiAssignmentAudit, ...] = ()
    family_contributions: tuple[SpuVsiFamilyContribution, ...] = ()


class _EligibleAssignment:
    """Internal mutable-free calculation row; never crosses the public boundary."""

    def __init__(
        self,
        assignment: SpuVsiTagAssignment,
        resolved_impact: ImpactLevel,
        impact_source: str,
        signed_score: int,
    ) -> None:
        self.assignment = assignment
        self.resolved_impact = resolved_impact
        self.impact_source = impact_source
        self.signed_score = signed_score


def _resolve_impact(
    assignment: SpuVsiTagAssignment,
) -> tuple[ImpactLevel, Literal["policy_default", "observed_impact", "impact_floor"]]:
    policy = assignment.policy
    if policy.impact_default is None:
        raise ValueError("eligible policy is missing impact_default")

    resolved = assignment.observed_impact or policy.impact_default
    source: Literal["policy_default", "observed_impact", "impact_floor"] = (
        "observed_impact"
        if assignment.observed_impact is not None
        else "policy_default"
    )
    if policy.impact_floor is not None and resolved < policy.impact_floor:
        resolved = policy.impact_floor
        source = "impact_floor"
    return resolved, source


def _signed_score(
    assignment: SpuVsiTagAssignment,
    impact: ImpactLevel,
    scoring_policy: SpuVsiScoringPolicy,
) -> int:
    polarity_policy = assignment.policy.polarity_policy
    if polarity_policy is PolarityPolicy.FIXED_POSITIVE:
        return int(impact)
    if polarity_policy is PolarityPolicy.FIXED_NEGATIVE:
        return -int(impact)
    if assignment.detected_polarity is DetectedPolarity.POSITIVE:
        return int(impact)
    if assignment.detected_polarity is DetectedPolarity.NEGATIVE:
        return -int(impact)
    return scoring_policy.neutral_tag_score


def _exclusion_reason(
    assignment: SpuVsiTagAssignment,
    scoring_policy: SpuVsiScoringPolicy,
) -> AssignmentExclusionReason | None:
    if assignment.assignment_confidence < scoring_policy.min_assignment_confidence:
        return AssignmentExclusionReason.BELOW_CONFIDENCE
    if assignment.policy.vsi_eligibility is VsiEligibility.EXCLUDE:
        return AssignmentExclusionReason.POLICY_EXCLUDED
    if (
        assignment.policy.spu_attribution_policy is SpuAttributionPolicy.CONDITIONAL
        and not assignment.attribution_confirmed
    ):
        return AssignmentExclusionReason.ATTRIBUTION_NOT_CONFIRMED
    if (
        assignment.policy.polarity_policy is PolarityPolicy.CONTEXTUAL
        and assignment.detected_polarity is None
    ):
        return AssignmentExclusionReason.CONTEXTUAL_POLARITY_MISSING
    return None


def _family_rank(row: _EligibleAssignment) -> tuple[float, int, float, str]:
    """Sort most important first, with conservative deterministic tie-breaking."""

    return (
        -abs(row.signed_score),
        0 if row.signed_score < 0 else 1,
        -row.assignment.assignment_confidence,
        row.assignment.assignment_id,
    )


def _round_score(value: float) -> float:
    return round(value, 6)


def score_spu_vsi_record(
    record: SpuVsiRecordInput,
    scoring_policy: SpuVsiScoringPolicy | None = None,
) -> SpuVsiRecordScore:
    """Calculate one SPU-VSI score without any external reads or side effects."""

    policy = scoring_policy or SpuVsiScoringPolicy()
    eligible: list[_EligibleAssignment] = []
    exclusions: dict[str, AssignmentExclusionReason] = {}

    for assignment in record.assignments:
        reason = _exclusion_reason(assignment, policy)
        if reason is not None:
            exclusions[assignment.assignment_id] = reason
            continue
        impact, impact_source = _resolve_impact(assignment)
        eligible.append(
            _EligibleAssignment(
                assignment=assignment,
                resolved_impact=impact,
                impact_source=impact_source,
                signed_score=_signed_score(assignment, impact, policy),
            )
        )

    families: dict[str, list[_EligibleAssignment]] = defaultdict(list)
    for row in eligible:
        family_id = row.assignment.policy.issue_family_id
        if family_id is None:  # Defensive; scored policy contract already forbids this.
            raise ValueError("eligible assignment is missing issue_family_id")
        families[family_id].append(row)

    selected_ids: set[str] = set()
    family_contributions: list[SpuVsiFamilyContribution] = []
    raw_family_sum = 0
    for family_id in sorted(families):
        ranked = sorted(families[family_id], key=_family_rank)
        selected = ranked[0]
        selected_ids.add(selected.assignment.assignment_id)
        raw_family_sum += selected.signed_score
        family_contributions.append(
            SpuVsiFamilyContribution(
                issue_family_id=family_id,
                selected_assignment_id=selected.assignment.assignment_id,
                signed_score=selected.signed_score,
                discarded_assignment_ids=tuple(
                    row.assignment.assignment_id for row in ranked[1:]
                ),
            )
        )

    normalized = 100.0 * math.tanh(raw_family_sum / policy.saturation_scale)
    normalized = max(policy.score_min, min(policy.score_max, normalized))

    critical_gates = tuple(
        sorted(
            {
                row.assignment.policy.critical_gate
                for row in eligible
                if row.assignment.policy.critical_gate is not CriticalGate.NONE
            },
            key=str,
        )
    )
    critical_gate_triggered = bool(critical_gates)
    final_score = normalized
    if critical_gate_triggered:
        final_score = min(normalized, policy.critical_record_ceiling)
    critical_cap_applied = final_score != normalized

    eligible_by_id = {
        row.assignment.assignment_id: row
        for row in eligible
    }
    audit: list[SpuVsiAssignmentAudit] = []
    for assignment in sorted(record.assignments, key=lambda item: item.assignment_id):
        row = eligible_by_id.get(assignment.assignment_id)
        if row is None:
            audit.append(
                SpuVsiAssignmentAudit(
                    assignment_id=assignment.assignment_id,
                    tag_id=assignment.tag_id,
                    issue_family_id=assignment.policy.issue_family_id,
                    assignment_confidence=assignment.assignment_confidence,
                    included=False,
                    exclusion_reason=exclusions[assignment.assignment_id],
                    critical_gate=assignment.policy.critical_gate,
                )
            )
            continue
        audit.append(
            SpuVsiAssignmentAudit(
                assignment_id=assignment.assignment_id,
                tag_id=assignment.tag_id,
                issue_family_id=assignment.policy.issue_family_id,
                assignment_confidence=assignment.assignment_confidence,
                included=True,
                resolved_impact=row.resolved_impact,
                impact_source=row.impact_source,
                signed_score=row.signed_score,
                selected_for_family=assignment.assignment_id in selected_ids,
                critical_gate=assignment.policy.critical_gate,
            )
        )

    has_eligible_signal = bool(eligible)
    return SpuVsiRecordScore(
        record_id=record.record_id,
        score_status=(
            SpuVsiScoreStatus.SCORED
            if has_eligible_signal
            else SpuVsiScoreStatus.NO_ELIGIBLE_ASSIGNMENTS
        ),
        score_quality_status=(
            ScoreQualityStatus.ELIGIBLE_SIGNAL
            if has_eligible_signal
            else ScoreQualityStatus.INSUFFICIENT_ELIGIBLE_SIGNAL
        ),
        raw_family_sum=raw_family_sum,
        normalized_score_before_critical_cap=_round_score(normalized),
        final_score=_round_score(final_score),
        critical_gate_triggered=critical_gate_triggered,
        critical_cap_applied=critical_cap_applied,
        critical_gates=critical_gates,
        included_assignment_count=len(eligible),
        excluded_assignment_count=len(record.assignments) - len(eligible),
        contributing_family_count=len(family_contributions),
        assignment_audit=tuple(audit),
        family_contributions=tuple(family_contributions),
    )
