"""Deterministic quality decisions over sanitized worker results."""

from __future__ import annotations

from collections.abc import Iterable
from enum import StrEnum

from pydantic import Field

from ..contracts.common import StrictFrozenModel
from ..contracts.dictionary import DictionaryRelease
from ..contracts.output import EvidenceMode, EvidenceReference, LabelResultStatus
from ..worker.models import ProviderCallStatus, RowExecutionResult


class RowQualityStatus(StrEnum):
    ACCEPTED = "accepted"
    NEEDS_REVIEW = "needs_review"
    BLOCKED = "blocked"
    FAILED = "failed"


class QualityGateStatus(StrEnum):
    PASSED = "passed"
    NEEDS_REVIEW = "needs_review"
    BLOCKED = "blocked"
    FAILED = "failed"


class QualityPolicy(StrictFrozenModel):
    confidence_floor: float = Field(default=0.9, ge=0, le=1)
    require_evidence: bool = True
    min_evidence_validation_rate: float = Field(default=1.0, ge=0, le=1)
    max_manual_review_rate: float = Field(default=0.0, ge=0, le=1)
    max_provider_error_rate: float = Field(default=0.0, ge=0, le=1)


class RowQualityDecision(StrictFrozenModel):
    client_row_id: str = Field(min_length=1)
    service_row_id: str = Field(min_length=1)
    status: RowQualityStatus
    raw_label_count: int = Field(ge=0)
    accepted_label_count: int = Field(ge=0)
    invalid_tag_count: int = Field(ge=0)
    orphan_tag_count: int = Field(ge=0)
    evidence_checked_count: int = Field(ge=0)
    evidence_valid_count: int = Field(ge=0)
    schema_valid: bool
    provider_error: bool
    needs_manual_review: bool
    quality_flags: tuple[str, ...] = ()


class QualityReport(StrictFrozenModel):
    job_id: str = Field(min_length=1)
    quality_gate_status: QualityGateStatus
    schema_valid_rate: float = Field(ge=0, le=1)
    invalid_tag_count: int = Field(ge=0)
    orphan_tag_count: int = Field(ge=0)
    raw_coverage: float = Field(ge=0, le=1)
    accepted_coverage: float = Field(ge=0, le=1)
    manual_review_rate: float = Field(ge=0, le=1)
    provider_error_rate: float = Field(ge=0, le=1)
    evidence_validation_rate: float = Field(ge=0, le=1)
    estimated_cost_usd: float = Field(default=0.0, ge=0)
    actual_cost_usd: float = Field(default=0.0, ge=0)
    blocking_reasons: tuple[str, ...] = ()


def evaluate_row_result(
    result: RowExecutionResult,
    release: DictionaryRelease,
    policy: QualityPolicy,
) -> RowQualityDecision:
    """Apply release, confidence and evidence gates without raw provider data."""

    release_tags = {tag.tag_id: tag for tag in release.tags}
    release_tag_ids = frozenset(release_tags)
    flags = list(result.result.quality_flags)
    invalid_count = 0
    orphan_count = 0
    accepted_count = 0
    evidence_valid_count = 0

    for label in result.result.labels:
        evidence_valid = _evidence_is_valid(label.evidence)
        if evidence_valid:
            evidence_valid_count += 1

        release_tag = release_tags.get(label.tag_id)
        if release_tag is None:
            invalid_count += 1
            _add_flag(flags, "invalid_tag")
            continue

        canonical_tag_id = release_tag.canonical_tag_id or release_tag.tag_id
        if (
            label.canonical_tag_id is not None
            and label.canonical_tag_id != canonical_tag_id
        ):
            orphan_count += 1
            _add_flag(flags, "canonical_mapping_mismatch")
            _add_flag(flags, "orphan_tag")
            continue
        if canonical_tag_id not in release_tag_ids:
            orphan_count += 1
            _add_flag(flags, "orphan_tag")
            continue
        if label.confidence < policy.confidence_floor:
            _add_flag(flags, "confidence_below_floor")
            continue
        if policy.require_evidence:
            if label.evidence is None:
                _add_flag(flags, "evidence_missing")
                continue
            if not evidence_valid:
                _add_flag(flags, "evidence_invalid")
                continue
        accepted_count += 1

    provider_error = (
        result.provider_call_status is ProviderCallStatus.ERROR
        or result.error_code is not None
    )
    schema_valid = (
        result.error_code != "PROVIDER_PAYLOAD_INVALID"
        and "provider_payload_invalid" not in result.result.quality_flags
    )
    if provider_error:
        _add_flag(flags, "provider_error")
    if not schema_valid:
        _add_flag(flags, "schema_invalid")

    needs_manual_review = (
        result.result.needs_manual_review
        or provider_error
        or invalid_count > 0
        or orphan_count > 0
        or bool(flags)
    )
    if provider_error or result.result.status is LabelResultStatus.FAILED:
        status = RowQualityStatus.FAILED
    elif (
        invalid_count > 0
        or orphan_count > 0
        or result.result.status is LabelResultStatus.BLOCKED
    ):
        status = RowQualityStatus.BLOCKED
    elif needs_manual_review:
        status = RowQualityStatus.NEEDS_REVIEW
    else:
        status = RowQualityStatus.ACCEPTED

    return RowQualityDecision(
        client_row_id=result.result.client_row_id,
        service_row_id=result.result.service_row_id,
        status=status,
        raw_label_count=len(result.result.labels),
        accepted_label_count=accepted_count,
        invalid_tag_count=invalid_count,
        orphan_tag_count=orphan_count,
        evidence_checked_count=len(result.result.labels),
        evidence_valid_count=evidence_valid_count,
        schema_valid=schema_valid,
        provider_error=provider_error,
        needs_manual_review=needs_manual_review,
        quality_flags=tuple(flags),
    )


def build_quality_report(
    job_id: str,
    *,
    row_results: Iterable[RowExecutionResult],
    release: DictionaryRelease,
    policy: QualityPolicy,
    estimated_cost_usd: float = 0.0,
    actual_cost_usd: float = 0.0,
) -> QualityReport:
    """Aggregate immutable row decisions into the public quality contract."""

    rows = tuple(row_results)
    service_row_ids = [row.result.service_row_id for row in rows]
    if len(service_row_ids) != len(set(service_row_ids)):
        raise ValueError("quality input contains duplicate service_row_id")
    if not rows:
        return QualityReport(
            job_id=job_id,
            quality_gate_status=QualityGateStatus.BLOCKED,
            schema_valid_rate=0.0,
            invalid_tag_count=0,
            orphan_tag_count=0,
            raw_coverage=0.0,
            accepted_coverage=0.0,
            manual_review_rate=0.0,
            provider_error_rate=0.0,
            evidence_validation_rate=0.0,
            estimated_cost_usd=estimated_cost_usd,
            actual_cost_usd=actual_cost_usd,
            blocking_reasons=("no_row_results",),
        )

    decisions = tuple(
        evaluate_row_result(row, release, policy) for row in rows
    )
    total = len(decisions)
    invalid_tag_count = sum(item.invalid_tag_count for item in decisions)
    orphan_tag_count = sum(item.orphan_tag_count for item in decisions)
    schema_valid_rate = _rate(
        sum(item.schema_valid for item in decisions), total
    )
    raw_coverage = _rate(
        sum(item.raw_label_count > 0 for item in decisions), total
    )
    accepted_coverage = _rate(
        sum(item.accepted_label_count > 0 for item in decisions), total
    )
    manual_review_rate = _rate(
        sum(item.needs_manual_review for item in decisions), total
    )
    provider_error_rate = _rate(
        sum(item.provider_error for item in decisions), total
    )
    evidence_checked = sum(item.evidence_checked_count for item in decisions)
    evidence_valid = sum(item.evidence_valid_count for item in decisions)
    evidence_validation_rate = (
        _rate(evidence_valid, evidence_checked) if evidence_checked else 1.0
    )

    reasons: list[str] = []
    if schema_valid_rate < 1.0:
        reasons.append("schema_invalid_rows_present")
    if invalid_tag_count:
        reasons.append("invalid_tags_present")
    if orphan_tag_count:
        reasons.append("orphan_tags_present")
    if provider_error_rate > policy.max_provider_error_rate:
        reasons.append("provider_error_rate_exceeded")
    if (
        policy.require_evidence
        and evidence_validation_rate < policy.min_evidence_validation_rate
    ):
        reasons.append("evidence_validation_rate_below_minimum")
    if manual_review_rate > policy.max_manual_review_rate:
        reasons.append("manual_review_rate_exceeded")

    if schema_valid_rate < 1.0 or invalid_tag_count or orphan_tag_count:
        gate_status = QualityGateStatus.BLOCKED
    elif provider_error_rate == 1.0:
        gate_status = QualityGateStatus.FAILED
    elif reasons:
        gate_status = QualityGateStatus.NEEDS_REVIEW
    else:
        gate_status = QualityGateStatus.PASSED

    return QualityReport(
        job_id=job_id,
        quality_gate_status=gate_status,
        schema_valid_rate=schema_valid_rate,
        invalid_tag_count=invalid_tag_count,
        orphan_tag_count=orphan_tag_count,
        raw_coverage=raw_coverage,
        accepted_coverage=accepted_coverage,
        manual_review_rate=manual_review_rate,
        provider_error_rate=provider_error_rate,
        evidence_validation_rate=evidence_validation_rate,
        estimated_cost_usd=estimated_cost_usd,
        actual_cost_usd=actual_cost_usd,
        blocking_reasons=tuple(reasons),
    )


def _rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 6)


def _evidence_is_valid(evidence: EvidenceReference | None) -> bool:
    if evidence is None:
        return False
    if evidence.mode is EvidenceMode.HASH:
        return evidence.sha256 is not None
    if evidence.mode is EvidenceMode.OFFSET:
        return (
            evidence.start is not None
            and evidence.end is not None
            and evidence.end > evidence.start
        )
    return evidence.sha256 is not None or (
        evidence.length is not None and evidence.length > 0
    )


def _add_flag(flags: list[str], value: str) -> None:
    if value not in flags:
        flags.append(value)
