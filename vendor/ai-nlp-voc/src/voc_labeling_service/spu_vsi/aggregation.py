"""Deterministic SPU-level aggregation and within-category ranking.

The aggregation layer consumes record scores already produced by ``scoring``.
It performs no data loading and requires the channel mix, category prior, and
measurement window to be supplied explicitly as versioned inputs.
"""

from __future__ import annotations

import math
import statistics
from collections import defaultdict
from enum import StrEnum
from typing import Literal, Sequence

from pydantic import Field, model_validator

from ..contracts.common import StrictFrozenModel
from .scoring import ScoreQualityStatus, SpuVsiRecordScore


class DuplicateStatus(StrEnum):
    """Record-level duplicate assessment supplied before aggregation."""

    UNIQUE = "unique"
    EXACT_DUPLICATE = "exact_duplicate"
    TEMPLATE_DUPLICATE = "template_duplicate"


class AggregationExclusionReason(StrEnum):
    """Why a record does not contribute to channel means."""

    INCOMPLETE_TEXT = "incomplete_text"
    SPU_ATTRIBUTION_NOT_UNIQUE = "spu_attribution_not_unique"
    INSUFFICIENT_ELIGIBLE_SIGNAL = "insufficient_eligible_signal"
    EXACT_DUPLICATE_REMOVED = "exact_duplicate_removed"


class SpuAggregateStatus(StrEnum):
    """Whether an SPU aggregate can enter formal ranking."""

    RANKABLE = "rankable"
    OBSERVE_ONLY = "observe_only"
    NO_SCORE = "no_score"


class CategoryRankingStatus(StrEnum):
    """Outcome of the within-category ranking gate."""

    RANKED = "ranked"
    SPU_NOT_RANKABLE = "spu_not_rankable"
    INSUFFICIENT_RANKABLE_PEERS = "insufficient_rankable_peers"


class ReferenceChannelWeight(StrictFrozenModel):
    """One frozen channel in the reference mix."""

    channel_id: str = Field(min_length=1, pattern=r"^[A-Za-z0-9_-]+$")
    weight: float = Field(gt=0.0, le=1.0)


class SpuVsiAggregationPolicy(StrictFrozenModel):
    """Versioned policy controlling comparability and ranking eligibility."""

    schema_version: Literal["spu_vsi_aggregation_policy_v1"] = (
        "spu_vsi_aggregation_policy_v1"
    )
    policy_id: str = Field(min_length=1)
    reference_channels: tuple[ReferenceChannelWeight, ...] = Field(min_length=1)
    min_total_records_for_ranking: int = Field(default=30, ge=1)
    min_records_per_reference_channel: int = Field(default=5, ge=1)
    category_prior_strength: float = Field(default=20.0, gt=0.0)
    min_rankable_spus_per_category: int = Field(default=3, ge=2)
    confidence_z: float = Field(default=1.96, gt=0.0)
    missing_reference_channel_action: Literal["no_composite"] = "no_composite"
    template_duplicate_action: Literal["observe_only"] = "observe_only"
    product_action_priority_included: Literal[False] = False

    @model_validator(mode="after")
    def _validate_reference_mix(self) -> "SpuVsiAggregationPolicy":
        channel_ids = [channel.channel_id for channel in self.reference_channels]
        if len(channel_ids) != len(set(channel_ids)):
            raise ValueError("reference channel_id values must be unique")
        total_weight = sum(channel.weight for channel in self.reference_channels)
        if not math.isclose(total_weight, 1.0, abs_tol=1e-9):
            raise ValueError("reference channel weights must sum to 1.0")
        return self


class SpuVsiCategoryPrior(StrictFrozenModel):
    """Frozen category baseline used only for small-sample shrinkage."""

    schema_version: Literal["spu_vsi_category_prior_v1"] = (
        "spu_vsi_category_prior_v1"
    )
    prior_id: str = Field(min_length=1)
    category_id: str = Field(min_length=1)
    measurement_window_id: str = Field(min_length=1)
    baseline_score: float = Field(ge=-100.0, le=100.0)
    source_spu_count: int = Field(ge=1)
    source_record_count: int = Field(ge=1)


class SpuVsiImportedRecordScore(StrictFrozenModel):
    """A frozen final score imported without fabricating record-scoring audit."""

    schema_version: Literal["spu_vsi_imported_record_score_v1"] = (
        "spu_vsi_imported_record_score_v1"
    )
    record_id: str = Field(min_length=1)
    score_quality_status: ScoreQualityStatus
    final_score: float = Field(ge=-100.0, le=100.0)
    provenance: Literal["frozen_record_score_export"] = "frozen_record_score_export"


class SpuVsiScoredRecord(StrictFrozenModel):
    """Record score plus aggregation quality metadata."""

    record_id: str = Field(min_length=1)
    channel_id: str = Field(min_length=1)
    is_complete_text: bool
    is_uniquely_attributed_to_spu: bool
    deduplication_key: str = Field(min_length=1)
    duplicate_status: DuplicateStatus = DuplicateStatus.UNIQUE
    score: SpuVsiRecordScore | SpuVsiImportedRecordScore

    @model_validator(mode="after")
    def _validate_score_identity(self) -> "SpuVsiScoredRecord":
        if self.score.record_id != self.record_id:
            raise ValueError("record_id must match score.record_id")
        if not -100.0 <= self.score.final_score <= 100.0:
            raise ValueError("score.final_score must be within [-100, 100]")
        return self


class SpuVsiAggregationInput(StrictFrozenModel):
    """All scored records for one SPU in one measurement window."""

    schema_version: Literal["spu_vsi_aggregation_input_v1"] = (
        "spu_vsi_aggregation_input_v1"
    )
    spu_id: str = Field(min_length=1)
    category_id: str = Field(min_length=1)
    measurement_window_id: str = Field(min_length=1)
    records: tuple[SpuVsiScoredRecord, ...] = ()

    @model_validator(mode="after")
    def _validate_unique_record_ids(self) -> "SpuVsiAggregationInput":
        record_ids = [record.record_id for record in self.records]
        if len(record_ids) != len(set(record_ids)):
            raise ValueError("record_id must be unique within one SPU window")
        return self


class SpuVsiAggregationRecordAudit(StrictFrozenModel):
    """Per-record inclusion and deduplication trace."""

    record_id: str
    channel_id: str
    included: bool
    exclusion_reason: AggregationExclusionReason | None = None
    duplicate_status: DuplicateStatus
    deduplication_key: str
    record_score: float


class SpuVsiChannelSummary(StrictFrozenModel):
    """Equal-weight mean and uncertainty for one observed channel."""

    channel_id: str
    is_reference_channel: bool
    reference_weight: float | None = None
    eligible_record_count: int = Field(ge=1)
    mean_score: float = Field(ge=-100.0, le=100.0)
    sample_standard_deviation: float | None = Field(default=None, ge=0.0)
    standard_error: float | None = Field(default=None, ge=0.0)


class SpuVsiAggregateResult(StrictFrozenModel):
    """SPU-level score before category ranking is attached."""

    schema_version: Literal["spu_vsi_aggregate_result_v1"] = (
        "spu_vsi_aggregate_result_v1"
    )
    spu_id: str
    category_id: str
    measurement_window_id: str
    aggregation_policy_id: str
    category_prior_id: str
    aggregate_status: SpuAggregateStatus
    quality_blockers: tuple[str, ...] = ()
    input_record_count: int = Field(ge=0)
    eligible_record_count: int = Field(ge=0)
    excluded_record_count: int = Field(ge=0)
    exact_duplicate_removed_count: int = Field(ge=0)
    template_duplicate_record_count: int = Field(ge=0)
    reference_channel_coverage: float = Field(ge=0.0, le=1.0)
    missing_reference_channels: tuple[str, ...] = ()
    effective_sample_size: float | None = Field(default=None, ge=0.0)
    raw_fixed_mix_score: float | None = Field(default=None, ge=-100.0, le=100.0)
    shrinkage_reliability: float | None = Field(default=None, ge=0.0, le=1.0)
    adjusted_spu_vsi: float | None = Field(default=None, ge=-100.0, le=100.0)
    adjusted_standard_error: float | None = Field(default=None, ge=0.0)
    adjusted_ci95_low: float | None = Field(default=None, ge=-100.0, le=100.0)
    adjusted_ci95_high: float | None = Field(default=None, ge=-100.0, le=100.0)
    channel_summaries: tuple[SpuVsiChannelSummary, ...] = ()
    record_audit: tuple[SpuVsiAggregationRecordAudit, ...] = ()
    product_action_priority_included: Literal[False] = False


class SpuVsiRankedResult(StrictFrozenModel):
    """Within-category rank and percentile for one aggregate."""

    aggregate: SpuVsiAggregateResult
    ranking_status: CategoryRankingStatus
    ranked_spu_count: int = Field(ge=0)
    category_rank: int | None = Field(default=None, ge=1)
    tie_count: int = Field(default=0, ge=0)
    category_percentile: float | None = Field(default=None, ge=0.0, le=100.0)
    percentile_direction: Literal["100_is_best_0_is_worst"] = (
        "100_is_best_0_is_worst"
    )


def _round(value: float) -> float:
    return round(value, 6)


def _base_exclusion_reason(
    record: SpuVsiScoredRecord,
) -> AggregationExclusionReason | None:
    if not record.is_complete_text:
        return AggregationExclusionReason.INCOMPLETE_TEXT
    if not record.is_uniquely_attributed_to_spu:
        return AggregationExclusionReason.SPU_ATTRIBUTION_NOT_UNIQUE
    if record.score.score_quality_status is not ScoreQualityStatus.ELIGIBLE_SIGNAL:
        return AggregationExclusionReason.INSUFFICIENT_ELIGIBLE_SIGNAL
    if record.duplicate_status is DuplicateStatus.EXACT_DUPLICATE:
        return AggregationExclusionReason.EXACT_DUPLICATE_REMOVED
    return None


def _channel_summary(
    channel_id: str,
    records: Sequence[SpuVsiScoredRecord],
    reference_weights: dict[str, float],
) -> SpuVsiChannelSummary:
    values = [record.score.final_score for record in records]
    mean_score = statistics.fmean(values)
    sample_sd = statistics.stdev(values) if len(values) >= 2 else None
    standard_error = sample_sd / math.sqrt(len(values)) if sample_sd is not None else None
    return SpuVsiChannelSummary(
        channel_id=channel_id,
        is_reference_channel=channel_id in reference_weights,
        reference_weight=reference_weights.get(channel_id),
        eligible_record_count=len(values),
        mean_score=_round(mean_score),
        sample_standard_deviation=_round(sample_sd) if sample_sd is not None else None,
        standard_error=_round(standard_error) if standard_error is not None else None,
    )


def aggregate_spu_vsi(
    aggregate_input: SpuVsiAggregationInput,
    policy: SpuVsiAggregationPolicy,
    category_prior: SpuVsiCategoryPrior,
) -> SpuVsiAggregateResult:
    """Aggregate one SPU using a fixed channel mix and explicit category prior."""

    if category_prior.category_id != aggregate_input.category_id:
        raise ValueError("category prior does not match aggregation category_id")
    if category_prior.measurement_window_id != aggregate_input.measurement_window_id:
        raise ValueError("category prior does not match measurement_window_id")

    base_eligible: list[SpuVsiScoredRecord] = []
    exclusion_by_id: dict[str, AggregationExclusionReason] = {}
    for record in aggregate_input.records:
        reason = _base_exclusion_reason(record)
        if reason is None:
            base_eligible.append(record)
        else:
            exclusion_by_id[record.record_id] = reason

    records_by_dedup_key: dict[str, list[SpuVsiScoredRecord]] = defaultdict(list)
    for record in base_eligible:
        records_by_dedup_key[record.deduplication_key].append(record)

    eligible: list[SpuVsiScoredRecord] = []
    for deduplication_key in sorted(records_by_dedup_key):
        candidates = sorted(
            records_by_dedup_key[deduplication_key],
            key=lambda record: (
                record.duplicate_status is DuplicateStatus.EXACT_DUPLICATE,
                record.record_id,
            ),
        )
        eligible.append(candidates[0])
        for duplicate in candidates[1:]:
            exclusion_by_id[duplicate.record_id] = (
                AggregationExclusionReason.EXACT_DUPLICATE_REMOVED
            )

    records_by_channel: dict[str, list[SpuVsiScoredRecord]] = defaultdict(list)
    for record in eligible:
        records_by_channel[record.channel_id].append(record)

    reference_weights = {
        channel.channel_id: channel.weight for channel in policy.reference_channels
    }
    channel_summaries = tuple(
        _channel_summary(channel_id, records_by_channel[channel_id], reference_weights)
        for channel_id in sorted(records_by_channel)
    )
    summaries_by_channel = {
        summary.channel_id: summary for summary in channel_summaries
    }

    missing_channels = tuple(
        sorted(set(reference_weights) - set(records_by_channel))
    )
    coverage = sum(
        weight
        for channel_id, weight in reference_weights.items()
        if channel_id in records_by_channel
    )

    blockers: list[str] = []
    if not eligible:
        blockers.append("no_eligible_records")
    blockers.extend(f"missing_reference_channel:{channel}" for channel in missing_channels)
    if len(eligible) < policy.min_total_records_for_ranking:
        blockers.append("total_sample_below_minimum")
    for channel_id in sorted(reference_weights):
        channel_count = len(records_by_channel.get(channel_id, ()))
        if channel_count < policy.min_records_per_reference_channel:
            blockers.append(f"channel_sample_below_minimum:{channel_id}")
    template_count = sum(
        record.duplicate_status is DuplicateStatus.TEMPLATE_DUPLICATE
        for record in eligible
    )
    if template_count:
        blockers.append("template_duplicate_detected")

    raw_score: float | None = None
    effective_sample_size: float | None = None
    reliability: float | None = None
    adjusted_score: float | None = None
    adjusted_se: float | None = None
    ci_low: float | None = None
    ci_high: float | None = None

    if not missing_channels and eligible:
        raw_score = sum(
            reference_weights[channel_id]
            * summaries_by_channel[channel_id].mean_score
            for channel_id in reference_weights
        )
        effective_sample_size = 1.0 / sum(
            (reference_weights[channel_id] ** 2)
            / summaries_by_channel[channel_id].eligible_record_count
            for channel_id in reference_weights
        )
        reliability = effective_sample_size / (
            effective_sample_size + policy.category_prior_strength
        )
        adjusted_score = (
            reliability * raw_score
            + (1.0 - reliability) * category_prior.baseline_score
        )

        channel_standard_errors = [
            summaries_by_channel[channel_id].standard_error
            for channel_id in reference_weights
        ]
        if all(value is not None for value in channel_standard_errors):
            raw_variance = sum(
                (reference_weights[channel_id] * summaries_by_channel[channel_id].standard_error)
                ** 2
                for channel_id in reference_weights
                if summaries_by_channel[channel_id].standard_error is not None
            )
            adjusted_se = reliability * math.sqrt(raw_variance)
            margin = policy.confidence_z * adjusted_se
            ci_low = max(-100.0, adjusted_score - margin)
            ci_high = min(100.0, adjusted_score + margin)

    if raw_score is None:
        aggregate_status = SpuAggregateStatus.NO_SCORE
    elif blockers:
        aggregate_status = SpuAggregateStatus.OBSERVE_ONLY
    else:
        aggregate_status = SpuAggregateStatus.RANKABLE

    audit = []
    eligible_ids = {record.record_id for record in eligible}
    for record in sorted(aggregate_input.records, key=lambda item: item.record_id):
        audit.append(
            SpuVsiAggregationRecordAudit(
                record_id=record.record_id,
                channel_id=record.channel_id,
                included=record.record_id in eligible_ids,
                exclusion_reason=exclusion_by_id.get(record.record_id),
                duplicate_status=record.duplicate_status,
                deduplication_key=record.deduplication_key,
                record_score=record.score.final_score,
            )
        )

    exact_duplicate_removed_count = sum(
        reason is AggregationExclusionReason.EXACT_DUPLICATE_REMOVED
        for reason in exclusion_by_id.values()
    )
    return SpuVsiAggregateResult(
        spu_id=aggregate_input.spu_id,
        category_id=aggregate_input.category_id,
        measurement_window_id=aggregate_input.measurement_window_id,
        aggregation_policy_id=policy.policy_id,
        category_prior_id=category_prior.prior_id,
        aggregate_status=aggregate_status,
        quality_blockers=tuple(blockers),
        input_record_count=len(aggregate_input.records),
        eligible_record_count=len(eligible),
        excluded_record_count=len(aggregate_input.records) - len(eligible),
        exact_duplicate_removed_count=exact_duplicate_removed_count,
        template_duplicate_record_count=template_count,
        reference_channel_coverage=_round(coverage),
        missing_reference_channels=missing_channels,
        effective_sample_size=(
            _round(effective_sample_size)
            if effective_sample_size is not None
            else None
        ),
        raw_fixed_mix_score=_round(raw_score) if raw_score is not None else None,
        shrinkage_reliability=_round(reliability) if reliability is not None else None,
        adjusted_spu_vsi=(
            _round(adjusted_score) if adjusted_score is not None else None
        ),
        adjusted_standard_error=(
            _round(adjusted_se) if adjusted_se is not None else None
        ),
        adjusted_ci95_low=_round(ci_low) if ci_low is not None else None,
        adjusted_ci95_high=_round(ci_high) if ci_high is not None else None,
        channel_summaries=channel_summaries,
        record_audit=tuple(audit),
    )


def rank_spu_vsi_category(
    aggregates: Sequence[SpuVsiAggregateResult],
    policy: SpuVsiAggregationPolicy,
) -> tuple[SpuVsiRankedResult, ...]:
    """Rank only formally eligible SPUs inside one category and one window."""

    if not aggregates:
        return ()
    categories = {aggregate.category_id for aggregate in aggregates}
    windows = {aggregate.measurement_window_id for aggregate in aggregates}
    policy_ids = {aggregate.aggregation_policy_id for aggregate in aggregates}
    spu_ids = [aggregate.spu_id for aggregate in aggregates]
    if len(categories) != 1:
        raise ValueError("category ranking requires exactly one category_id")
    if len(windows) != 1:
        raise ValueError("category ranking requires exactly one measurement_window_id")
    if policy_ids != {policy.policy_id}:
        raise ValueError("aggregate policy_id does not match ranking policy")
    if len(spu_ids) != len(set(spu_ids)):
        raise ValueError("spu_id must be unique within one category ranking")

    rankable = sorted(
        (
            aggregate
            for aggregate in aggregates
            if aggregate.aggregate_status is SpuAggregateStatus.RANKABLE
            and aggregate.adjusted_spu_vsi is not None
        ),
        key=lambda aggregate: (-aggregate.adjusted_spu_vsi, aggregate.spu_id),
    )
    enough_peers = len(rankable) >= policy.min_rankable_spus_per_category
    rank_details: dict[str, tuple[int, int, float]] = {}
    if enough_peers:
        index = 0
        while index < len(rankable):
            score = rankable[index].adjusted_spu_vsi
            end = index
            while (
                end + 1 < len(rankable)
                and rankable[end + 1].adjusted_spu_vsi == score
            ):
                end += 1
            rank = index + 1
            average_rank = ((index + 1) + (end + 1)) / 2
            percentile = (
                50.0
                if len(rankable) == 1
                else 100.0 * (len(rankable) - average_rank) / (len(rankable) - 1)
            )
            tie_count = end - index + 1
            for tied_index in range(index, end + 1):
                rank_details[rankable[tied_index].spu_id] = (
                    rank,
                    tie_count,
                    _round(percentile),
                )
            index = end + 1

    results = []
    for aggregate in sorted(aggregates, key=lambda item: item.spu_id):
        if aggregate.aggregate_status is not SpuAggregateStatus.RANKABLE:
            results.append(
                SpuVsiRankedResult(
                    aggregate=aggregate,
                    ranking_status=CategoryRankingStatus.SPU_NOT_RANKABLE,
                    ranked_spu_count=len(rankable),
                )
            )
        elif not enough_peers:
            results.append(
                SpuVsiRankedResult(
                    aggregate=aggregate,
                    ranking_status=CategoryRankingStatus.INSUFFICIENT_RANKABLE_PEERS,
                    ranked_spu_count=len(rankable),
                )
            )
        else:
            rank, tie_count, percentile = rank_details[aggregate.spu_id]
            results.append(
                SpuVsiRankedResult(
                    aggregate=aggregate,
                    ranking_status=CategoryRankingStatus.RANKED,
                    ranked_spu_count=len(rankable),
                    category_rank=rank,
                    tie_count=tie_count,
                    category_percentile=percentile,
                )
            )
    return tuple(results)
